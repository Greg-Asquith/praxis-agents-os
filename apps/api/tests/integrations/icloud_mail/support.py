# apps/api/tests/integrations/icloud_mail/support.py

"""A scripted in-memory IMAP server behind the real imaplib client, and a fake SMTP server."""

import imaplib
import re
import smtplib
from dataclasses import dataclass, field

_LITERAL = re.compile(rb"\{(\d+)\}\r\n$")
_TOKEN = re.compile(rb'"(?:[^"\\]|\\.)*"|\([^)]*\)|\S+')


@dataclass
class FakeMessage:
    raw: bytes
    flags: set[str] = field(default_factory=set)
    internaldate: str = "09-Dec-2026 09:30:00 +0000"


@dataclass
class FakeFolder:
    uidvalidity: int
    messages: dict[int, FakeMessage] = field(default_factory=dict)
    flags: str = "\\HasNoChildren"


class FakeImapServer:
    """Speaks just enough IMAP4rev1 for the client and records every command.

    It applies the real \\Seen rules, so a client that selects read-write or
    fetches without PEEK leaves a visible trace on the message flags.
    """

    def __init__(self, *, usernames: set[str], password: str, folders: dict[str, FakeFolder]):
        self.usernames = usernames
        self.password = password
        self.folders = folders
        self.commands: list[str] = []
        self.logins: list[str] = []
        # Raised after an APPEND is stored, as when the reply to it is lost.
        self.append_error: Exception | None = None

    def connect(self) -> "FakeImap":
        return FakeImap(self)

    def handle(self, tag: bytes, line: bytes, literal: bytes | None, state: dict) -> list[bytes]:
        tokens = _TOKEN.findall(line)
        command = tokens[0].upper().decode()
        if command == "UID":
            command = f"UID {tokens[1].upper().decode()}"
            tokens = tokens[1:]
        self.commands.append(command)
        args = tokens[1:]
        handler = getattr(self, "_" + command.replace(" ", "_").lower())
        untagged, status = handler(args, literal, state)
        return [*untagged, tag + b" " + status]

    def _capability(self, _args, _literal, _state):
        return [b"* CAPABILITY IMAP4rev1 ESEARCH SORT IDLE"], b"OK done"

    def _login(self, args, _literal, state):
        username = _unquote(args[0]).decode()
        self.logins.append(username)
        if username in self.usernames and _unquote(args[1]).decode() == self.password:
            state["authenticated"] = True
            return [], b"OK logged in"
        return [], b"NO [AUTHENTICATIONFAILED] Authentication Failed"

    def _list(self, _args, _literal, _state):
        return [
            f'* LIST ({folder.flags}) "/" "{name}"'.encode()
            for name, folder in self.folders.items()
        ], b"OK done"

    def _status(self, args, _literal, _state):
        name = _unquote(args[0]).decode()
        messages = self.folders[name].messages
        unseen = sum("\\Seen" not in message.flags for message in messages.values())
        return [
            f'* STATUS "{name}" (MESSAGES {len(messages)} UNSEEN {unseen})'.encode()
        ], b"OK done"

    def _select(self, args, literal, state, *, readonly=False):
        name = _unquote(args[0]).decode()
        folder = self.folders.get(name)
        if folder is None:
            return [], b"NO Mailbox does not exist"
        state.update(folder=folder, readonly=readonly)
        return [
            f"* {len(folder.messages)} EXISTS".encode(),
            f"* OK [UIDVALIDITY {folder.uidvalidity}] UIDs valid".encode(),
        ], b"OK [READ-ONLY] done" if readonly else b"OK [READ-WRITE] done"

    def _examine(self, args, literal, state):
        return self._select(args, literal, state, readonly=True)

    def _uid_search(self, args, literal, state):
        folder: FakeFolder = state["folder"]
        keys = [token.upper() for token in args if token.upper() not in {b"CHARSET", b"UTF-8"}]
        uids = sorted(folder.messages)
        index = 0
        while index < len(keys):
            key = keys[index]
            if key == b"UNSEEN":
                uids = [uid for uid in uids if "\\Seen" not in folder.messages[uid].flags]
                index += 1
            elif key == b"UID":
                low, high = (int(value) for value in keys[index + 1].split(b":"))
                uids = [uid for uid in uids if low <= uid <= high]
                index += 2
            elif key == b"HEADER":
                needle = _unquote(keys[index + 2]).lower()
                uids = [uid for uid in uids if needle in folder.messages[uid].raw.lower()]
                index += 3
            elif key in {b"FROM", b"SUBJECT", b"TEXT"}:
                value = keys[index + 1] if index + 1 < len(keys) else None
                needle = (_unquote(value) if value is not None else literal or b"").lower()
                uids = [uid for uid in uids if needle in folder.messages[uid].raw.lower()]
                index += 2
            else:
                index += 1
        return [b"* SEARCH " + b" ".join(str(uid).encode() for uid in uids)], b"OK done"

    def _uid_fetch(self, args, _literal, state):
        folder: FakeFolder = state["folder"]
        items = b" ".join(args[1:]).upper()
        responses: list[bytes] = []
        for sequence, uid in enumerate(int(value) for value in args[0].split(b",")):
            message = folder.messages.get(uid)
            if message is None:
                continue
            marks_read = re.search(rb"BODY\[|RFC822(?!\.SIZE)", items) is not None
            if marks_read and not state["readonly"]:
                message.flags.add("\\Seen")
            header, _sep, _body = message.raw.partition(b"\r\n\r\n")
            content = message.raw if b"BODY.PEEK[]" in items or b"BODY[]" in items else header
            flags = " ".join(sorted(message.flags)).encode()
            responses.append(
                f"* {sequence + 1} FETCH (UID {uid} FLAGS (".encode()
                + flags
                + f') INTERNALDATE "{message.internaldate}" RFC822.SIZE {len(message.raw)}'.encode()
                + f" BODY[] {{{len(content)}}}\r\n".encode()
                + content
                + b")"
            )
        return responses, b"OK done"

    def _uid_store(self, args, _literal, state):
        if not state["readonly"]:
            state["folder"].messages[int(args[0])].flags.update(args[2].decode()[1:-1].split())
        return [], b"OK done"

    def _uid_expunge(self, args, _literal, state):
        messages = state["folder"].messages
        uid = int(args[0])
        if not state["readonly"] and "\\Deleted" in messages[uid].flags:
            del messages[uid]
        return [], b"OK done"

    def _append(self, args, literal, _state):
        folder = self.folders.get(_unquote(args[0]).decode())
        if folder is None:
            return [], b"NO [TRYCREATE] Mailbox does not exist"
        uid = max(folder.messages, default=0) + 1
        folder.messages[uid] = FakeMessage(literal or b"", set(args[1].decode()[1:-1].split()))
        if self.append_error is not None:
            raise self.append_error
        return [], f"OK [APPENDUID {folder.uidvalidity} {uid}] done".encode()

    def _logout(self, _args, _literal, _state):
        return [b"* BYE logging out"], b"OK done"


class FakeImap(imaplib.IMAP4):
    """imaplib.IMAP4 with its socket replaced by the fake server."""

    def __init__(self, server: FakeImapServer) -> None:
        self._server = server
        self._outgoing = bytearray(b"* OK fake iCloud ready\r\n")
        self._incoming = b""
        self._pending: tuple[bytes, bytes, int] | None = None
        self._state: dict = {"readonly": True}
        super().__init__("imap.example.test", 993, timeout=1)

    def open(self, host="", port=993, timeout=None) -> None:
        self.host = host
        self.port = port

    def send(self, data: bytes) -> None:
        self._incoming += data
        while self._incoming:
            if self._pending is not None:
                tag, line, size = self._pending
                if len(self._incoming) < size + 2:
                    return
                literal, self._incoming = self._incoming[:size], self._incoming[size + 2 :]
                self._pending = None
                self._respond(tag, line, literal)
                continue
            line, sep, rest = self._incoming.partition(b"\r\n")
            if not sep:
                return
            self._incoming = rest
            tag, _space, command = (line + b"\r\n").partition(b" ")
            match = _LITERAL.search(command)
            if match:
                self._pending = (tag, command[: match.start()], int(match.group(1)))
                self._outgoing += b"+ go ahead\r\n"
            else:
                self._respond(tag, command.rstrip(b"\r\n"), None)

    def _respond(self, tag: bytes, line: bytes, literal: bytes | None) -> None:
        for response in self._server.handle(tag, line, literal, self._state):
            self._outgoing += response + b"\r\n"

    def readline(self) -> bytes:
        line, sep, rest = bytes(self._outgoing).partition(b"\r\n")
        self._outgoing = bytearray(rest)
        return line + sep

    def read(self, size: int) -> bytes:
        data = bytes(self._outgoing[:size])
        del self._outgoing[:size]
        return data

    def shutdown(self) -> None:
        pass


def _unquote(value: bytes) -> bytes:
    if value.startswith(b'"') and value.endswith(b'"'):
        return re.sub(rb"\\(.)", rb"\1", value[1:-1])
    return value


def email_bytes(*, sender: str, to: str, subject: str, body: str, html: str | None = None) -> bytes:
    headers = (
        f"From: {sender}\r\nTo: {to}\r\nSubject: {subject}\r\n"
        "Date: Wed, 09 Dec 2026 09:30:00 +0000\r\nMessage-ID: <m1@example.com>\r\n"
        "MIME-Version: 1.0\r\n"
    )
    if html is None:
        return (headers + f"Content-Type: text/plain; charset=utf-8\r\n\r\n{body}\r\n").encode()
    return (
        headers + 'Content-Type: multipart/mixed; boundary="b1"\r\n\r\n'
        '--b1\r\nContent-Type: multipart/alternative; boundary="b2"\r\n\r\n'
        f"--b2\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{body}\r\n"
        f"--b2\r\nContent-Type: text/html; charset=utf-8\r\n\r\n{html}\r\n--b2--\r\n"
        "--b1\r\nContent-Type: application/pdf\r\n"
        'Content-Disposition: attachment; filename="invoice.pdf"\r\n'
        "Content-Transfer-Encoding: base64\r\n\r\nJVBERi0xLjQK\r\n--b1--\r\n"
    ).encode()


class FakeSmtpServer:
    """Records the SMTP conversation and can refuse a recipient or lose the reply to the data."""

    def __init__(
        self,
        *,
        password: str,
        refuse: frozenset[str] = frozenset(),
        data_error: Exception | None = None,
    ):
        self.password = password
        self.refuse = refuse
        self.data_error = data_error
        self.data_reply = (250, b"2.0.0 OK queued")
        self.commands: list[str] = []
        self.envelope: list[str] = []
        self.messages: list[bytes] = []

    def connect(self) -> "FakeSmtp":
        return FakeSmtp(self)


class FakeSmtp:
    """The smtplib.SMTP methods the client calls, answered by the fake server."""

    def __init__(self, server: FakeSmtpServer) -> None:
        self._server = server

    def starttls(self, *, context) -> None:
        self._server.commands.append("STARTTLS")

    def login(self, user: str, password: str) -> None:
        self._server.commands.append(f"AUTH {user}")
        if password != self._server.password:
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Authentication failed")

    def ehlo_or_helo_if_needed(self) -> None:
        self._server.commands.append("EHLO")

    def mail(self, sender: str) -> tuple[int, bytes]:
        self._server.commands.append(f"MAIL FROM:{sender}")
        return 250, b"OK"

    def rcpt(self, recipient: str) -> tuple[int, bytes]:
        self._server.commands.append(f"RCPT TO:{recipient}")
        if recipient in self._server.refuse:
            return 550, b"5.1.1 mailbox unavailable"
        self._server.envelope.append(recipient)
        return 250, b"OK"

    def rset(self) -> None:
        self._server.commands.append("RSET")

    def data(self, message: bytes) -> tuple[int, bytes]:
        self._server.commands.append("DATA")
        self._server.messages.append(message)
        if self._server.data_error is not None:
            raise self._server.data_error
        return self._server.data_reply

    def quit(self) -> None:
        self._server.commands.append("QUIT")
