# apps/api/services/artifacts/domain.py

"""Artifact types and serving security policy."""

from urllib.parse import urlsplit

from core.settings import settings

ARTIFACT_TYPES = frozenset({"html", "markdown", "mermaid", "csv", "image-ref", "widget"})
CREATABLE_ARTIFACT_TYPES = frozenset({"html", "markdown", "mermaid", "csv"})
CLEANUP_PLATFORM_ARTIFACT_OBJECT_KIND = "platform.artifacts.cleanup_object"
CLEANUP_ARTIFACT_COPY_KIND = "artifacts.cleanup_copy"
ARTIFACT_EXTENSIONS = {
    "html": ".html",
    "markdown": ".md",
    "mermaid": ".mmd",
    "csv": ".csv",
    "widget": ".html",
}
ARTIFACT_CONTENT_TYPES = {
    "html": "text/html; charset=utf-8",
    "markdown": "text/plain; charset=utf-8",
    "mermaid": "text/plain; charset=utf-8",
    "csv": "text/plain; charset=utf-8",
    "widget": "text/html; charset=utf-8",
}
ARTIFACT_STORAGE_CONTENT_TYPES = {
    "html": "text/html",
    "markdown": "text/markdown",
    "mermaid": "text/plain",
    "csv": "text/csv",
    "widget": "text/html",
}


def artifact_frame_ancestors() -> str:
    ancestors = ["'self'"]
    for candidate in (settings.FRONTEND_URL, *settings.cors_origins_list):
        parsed = urlsplit(candidate)
        if parsed.scheme and parsed.netloc:
            origin = f"{parsed.scheme}://{parsed.netloc}"
            if origin not in ancestors:
                ancestors.append(origin)
    return " ".join(ancestors)


# No allow-same-origin: the document stays in an opaque origin. Downloads, new tabs,
# and print work; connect-src 'none' means a download only holds what the page has.
HTML_SANDBOX_TOKENS = (
    "allow-scripts allow-downloads allow-popups allow-popups-to-escape-sandbox allow-modals"
)


# A widget only runs scripts: it can't open a window, download, or show a modal dialog.
WIDGET_SANDBOX_TOKENS = "allow-scripts"
# Script can't turn a string into markup, so it can't build a frame or link that way.
_WIDGET_TRUSTED_TYPES = "require-trusted-types-for 'script'; trusted-types 'none'"
# An empty list refuses every connection the page starts, which includes WebRTC, preconnect,
# and moving itself to another address. Only Chromium reads it; the kit covers other browsers.
_NO_CONNECTIONS = "()"


def build_html_csp(
    *, connect_src: str, frame_ancestors: str, sandbox: str = HTML_SANDBOX_TOKENS
) -> str:
    return (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src data: blob:; font-src data:; "
        f"connect-src {connect_src}; frame-ancestors {frame_ancestors}; "
        f"base-uri 'none'; form-action 'none'; object-src 'none'; sandbox {sandbox}"
    )


def build_plain_csp(*, frame_ancestors: str) -> str:
    return (
        f"default-src 'none'; frame-ancestors {frame_ancestors}; "
        "base-uri 'none'; form-action 'none'; sandbox"
    )


# Markdown and CSV served as rendered pages: inline styles and data images, no scripts.
def build_document_csp(*, frame_ancestors: str) -> str:
    return (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
        f"frame-ancestors {frame_ancestors}; base-uri 'none'; form-action 'none'; sandbox"
    )


def serving_headers(
    *, artifact_type: str, content_type: str, rendered: bool = False
) -> dict[str, str]:
    frame_ancestors = artifact_frame_ancestors()
    if artifact_type == "html":
        csp = build_html_csp(connect_src="'none'", frame_ancestors=frame_ancestors)
    elif artifact_type == "widget":
        csp = f"{_WIDGET_TRUSTED_TYPES}; " + build_html_csp(
            connect_src="'none'", frame_ancestors=frame_ancestors, sandbox=WIDGET_SANDBOX_TOKENS
        )
    elif rendered:
        csp = build_document_csp(frame_ancestors=frame_ancestors)
    else:
        csp = build_plain_csp(frame_ancestors=frame_ancestors)
    headers = {
        "Content-Type": content_type,
        "Content-Security-Policy": csp,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
    }
    if artifact_type == "widget":
        headers["Connection-Allowlist"] = _NO_CONNECTIONS
    return headers
