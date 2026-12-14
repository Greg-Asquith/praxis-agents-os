# apps/api/integrations/google_drive/sheets/operations/ranges.py

"""A1 ranges: parsing, formatting, and the bounds a read cuts to."""

import re
from dataclasses import dataclass, replace

MAX_COLUMN = 18_278  # ZZZ, the widest grid Sheets allows.
_CORNER = re.compile(r"^(?:\$?([A-Za-z]{1,3}))?(?:\$?(\d{1,8}))?$")


@dataclass(frozen=True)
class A1Range:
    """One A1 range. `sheet` keeps the sheet part as written, quotes included."""

    sheet: str | None
    start_column: int | None
    start_row: int | None
    end_column: int | None
    end_row: int | None

    @property
    def bounded(self) -> bool:
        return None not in (self.start_column, self.start_row, self.end_column, self.end_row)

    @property
    def width(self) -> int | None:
        if self.start_column is None or self.end_column is None:
            return None
        return self.end_column - self.start_column + 1

    def rows(self, first: int, last: int) -> "A1Range":
        return replace(self, start_row=first, end_row=last)

    def a1(self) -> str:
        start = f"{column_letters(self.start_column)}{self.start_row or ''}"
        end = f"{column_letters(self.end_column)}{self.end_row or ''}"
        cells = start if (start == end and self.bounded) else f"{start}:{end}"
        return f"{self.sheet}!{cells}" if self.sheet else cells


def parse_a1(text: str) -> A1Range | None:
    """Parses `[sheet!]A1[:B2]`, including column-only and row-only forms, else None.

    Named ranges, R1C1 ranges, and a bare sheet name return None; Google still reads them.
    """
    sheet, cells = _split_sheet(text.strip())
    if cells is None:
        return None
    start_text, _, end_text = cells.partition(":")
    start = _corner(start_text)
    end = _corner(end_text or start_text)
    if start is None or end is None:
        return None
    (start_column, start_row), (end_column, end_row) = start, end
    # A range like `A:5` mixes a column with a row, so it isn't one A1 form.
    if (start_column is None) != (end_column is None) or (start_row is None) != (end_row is None):
        return None
    if start_column is not None and end_column is not None and start_column > end_column:
        start_column, end_column = end_column, start_column
    if start_row is not None and end_row is not None and start_row > end_row:
        start_row, end_row = end_row, start_row
    return A1Range(sheet, start_column, start_row, end_column, end_row)


def column_letters(index: int | None) -> str:
    """Returns the letters for a 1-based column index, such as 28 for AB."""
    if index is None:
        return ""
    letters = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def quoted_sheet(title: str) -> str:
    """Quotes a sheet title for an A1 range, doubling any quote inside it."""
    return "'" + title.replace("'", "''") + "'"


def _split_sheet(text: str) -> tuple[str | None, str | None]:
    if text.startswith("'"):
        index = 1
        while index < len(text):
            if text[index] == "'":
                if text[index + 1 : index + 2] == "'":
                    index += 2
                    continue
                break
            index += 1
        if text[index + 1 : index + 2] != "!":
            return None, None
        return text[: index + 1], text[index + 2 :]
    if "!" in text:
        sheet, _, cells = text.partition("!")
        return (sheet or None), cells
    return None, text


def _corner(text: str) -> tuple[int | None, int | None] | None:
    match = _CORNER.fullmatch(text)
    if match is None or not text:
        return None
    letters, digits = match.groups()
    column = _column_index(letters) if letters else None
    row = int(digits) if digits else None
    if (column is not None and column > MAX_COLUMN) or row == 0:
        return None
    return column, row


def _column_index(letters: str) -> int:
    index = 0
    for letter in letters.upper():
        index = index * 26 + ord(letter) - 64
    return index
