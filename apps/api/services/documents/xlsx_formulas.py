# apps/api/services/documents/xlsx_formulas.py

"""Formula reference checks, sheet renames, and row and column moves for workbook edits.

Runs only inside the document worker. openpyxl doesn't evaluate or rewrite
formulas, so edits tokenise them to find sheet, name, and table references.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from services.documents.xlsx_model import MAX_COLUMNS, MAX_ROWS

_CELL = r"\$?[A-Za-z]{1,3}\$?[0-9]{1,7}"
_REFERENCE = re.compile(
    rf"^(?:{_CELL}(?::{_CELL})?|\$?[A-Za-z]{{1,3}}:\$?[A-Za-z]{{1,3}}|\$?[0-9]{{1,7}}:\$?[0-9]{{1,7}})$"
)
_PLAIN_SHEET = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")
# LET and LAMBDA declare local names that aren't workbook names.
_LOCAL_NAME_FUNCTIONS = ("LET(", "LAMBDA(", "_XLFN.LET(", "_XLFN.LAMBDA(")
_CELL_END = re.compile(r"^(\$?)([A-Za-z]{1,3})(\$?)([0-9]{1,7})$")
_COLUMN_END = re.compile(r"^(\$?)([A-Za-z]{1,3})$")
_ROW_END = re.compile(r"^(\$?)([0-9]{1,7})$")
# A range that ends in a function, such as A1:INDEX(, reaches the tokeniser as one function token.
_RANGE_TO_FUNCTION = re.compile(r"^(.+):([A-Za-z_][A-Za-z0-9_.]*\()$")
# A structured reference's column or specifier, with ' escaping the next character.
_TABLE_ITEM = re.compile(r"\[((?:'.|[^\[\]'])*)\]")
_TABLE_ESCAPE = re.compile(r"'(.)")


@dataclass(frozen=True)
class WorkbookNames:
    """Sheet, defined, and table names a formula can refer to, compared without case.

    `names` are workbook-level; `local_names` are keyed by the sheet that owns them.
    """

    sheets: frozenset[str]
    names: frozenset[str]
    local_names: Mapping[str, frozenset[str]]
    tables: frozenset[str]

    def has_name(self, defined: str, sheet: str | None) -> bool:
        key = defined.casefold()
        return key in self.names or (
            sheet is not None and key in self.local_names.get(sheet.casefold(), frozenset())
        )


def formula_problems(formula: str, known: WorkbookNames, *, sheet: str | None) -> list[str]:
    """Returns what's wrong with a formula's references, or an empty list.

    `sheet` is the sheet the formula lives on, which decides the local names it
    can use without a sheet prefix; None for a workbook-level name.
    """
    tokens = _tokens(formula)
    if tokens is None:
        return ["isn't a formula Excel can read"]
    local_names = any(
        token.type == "FUNC" and token.value.upper().startswith(_LOCAL_NAME_FUNCTIONS)
        for token in tokens
    )
    problems = []
    for token in tokens:
        if token.type != "OPERAND" or token.subtype not in ("RANGE", "ERROR"):
            continue
        if "#REF!" in token.value.upper():
            problems.append("refers to a deleted cell or sheet (#REF!)")
        elif token.subtype == "RANGE":
            problem = _reference_problem(token.value, known, sheet, local_names=local_names)
            if problem is not None:
                problems.append(problem)
    return problems


def referenced_sheets(formula: str) -> set[str]:
    """Returns the sheet names a formula refers to, compared without case."""
    sheets: set[str] = set()
    for token in _tokens(formula) or []:
        if token.type == "OPERAND" and token.subtype == "RANGE" and "!" in token.value:
            sheets.update(
                sheet.casefold() for sheet in _sheet_names(token.value.rpartition("!")[0])
            )
    return sheets


def rename_sheet(formula: str, old: str, new: str) -> str:
    """Returns the formula with references to sheet `old` pointing at `new`."""
    tokens = _tokens(formula)
    if tokens is None or not formula.startswith("="):
        return formula
    changed = False
    for token in tokens:
        if token.type != "OPERAND" or token.subtype != "RANGE" or "!" not in token.value:
            continue
        prefix, _, reference = token.value.rpartition("!")
        sheets = _sheet_names(prefix)
        if not sheets or not any(sheet.casefold() == old.casefold() for sheet in sheets):
            continue
        renamed = [new if sheet.casefold() == old.casefold() else sheet for sheet in sheets]
        token.value = f"{_quote(':'.join(renamed))}!{reference}"
        changed = True
    return "=" + "".join(token.value for token in tokens) if changed else formula


def _tokens(formula: str) -> list[Any] | None:
    from openpyxl.formula.tokenizer import Tokenizer, TokenizerError

    try:
        return Tokenizer(formula).items
    except (TokenizerError, IndexError, ValueError):
        return None


def _reference_problem(
    value: str, known: WorkbookNames, sheet: str | None, *, local_names: bool
) -> str | None:
    prefix, _, reference = value.rpartition("!")
    if prefix:
        if prefix.lstrip("'").startswith("["):
            return None
        sheets = _sheet_names(prefix)
        for named in sheets:
            if named.casefold() not in known.sheets:
                return f"refers to sheet {named[:100]!r}, which doesn't exist"
        # A sheet prefix picks the sheet whose local names apply.
        sheet = sheets[0] if len(sheets) == 1 else None
    if _REFERENCE.match(reference):
        return None
    if "[" in reference:
        table = reference.split("[", 1)[0]
        if table and table.casefold() not in known.tables:
            return f"refers to table {table[:100]!r}, which doesn't exist"
        return None
    if local_names or known.has_name(reference, sheet):
        return None
    return f"uses the name {reference[:100]!r}, which isn't defined"


def _sheet_names(prefix: str) -> list[str]:
    """Splits a sheet prefix, including a quoted or 3D one such as 'Q1:Q4', into sheet names."""
    if prefix.startswith("'") and prefix.endswith("'") and len(prefix) > 1:
        prefix = prefix[1:-1].replace("''", "'")
    if not prefix or prefix.startswith("["):
        return []
    return prefix.split(":")


def _quote(sheet: str) -> str:
    if _PLAIN_SHEET.match(sheet) and not _REFERENCE.match(sheet):
        return sheet
    return "'" + sheet.replace("'", "''") + "'"


@dataclass(frozen=True)
class CellMove:
    """Rows or columns inserted or deleted on one sheet.

    An insert adds `count` before `at`; a delete removes `count` from `at` on.
    Positions are 1-based. `removed_table_columns` maps each table name a
    delete cuts through to the column names it removes, both casefolded.
    """

    sheet: str
    axis: Literal["row", "column"]
    at: int
    count: int
    delete: bool
    removed_table_columns: Mapping[str, frozenset[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class MovedFormula:
    """A formula after a move, and the references in it that now read #REF!, as they were."""

    formula: str
    lost: tuple[str, ...] = ()


class UnmovableFormulaError(Exception):
    """A formula has a reference the move can't rewrite with certainty.

    The message completes a sentence that starts with what holds the formula.
    """


def move_references(
    formula: str, move: CellMove, *, sheet: str | None, table: str | None = None
) -> MovedFormula:
    """Returns the formula with every reference into the moved cells following them.

    `sheet` is the sheet the formula lives on, which unqualified references
    point at; None for a workbook-level name. `table` is the table the formula
    lives in, which a structured reference without a table name, such as
    [@Amount], points at. A reference wholly inside a
    deleted block becomes #REF!, as Excel does. Raises UnmovableFormulaError for a
    formula that can't be read or a reference this can't rewrite.
    """
    if not formula.startswith("="):
        return MovedFormula(formula)
    tokens = _tokens(formula)
    if tokens is None:
        raise UnmovableFormulaError("isn't a formula Excel can read")
    lost: list[str] = []
    changed = False
    for token in tokens:
        if token.type == "OPERAND" and token.subtype == "RANGE":
            value = _move_operand(token.value, move, sheet, lost, table)
        elif token.type == "FUNC" and token.subtype == "OPEN":
            value = _move_function_start(token.value, move, sheet)
        else:
            continue
        if value != token.value:
            token.value = value
            changed = True
    if not changed:
        return MovedFormula(formula)
    return MovedFormula("=" + "".join(token.value for token in tokens), tuple(lost))


def move_range(reference: str, move: CellMove) -> str | None:
    """Returns an A1 reference on the moved sheet after the move, or None when it was deleted.

    Takes a cell, a range, or whole rows or columns, without a sheet name. A
    range keeps its absolute markers and grows or shrinks with an insert or a
    delete inside it. Anything else is returned as it was.
    """
    first_text, _, last_text = reference.partition(":")
    first, last = _end(first_text), _end(last_text or first_text)
    if first is None or last is None:
        return reference
    axis = 1 if move.axis == "row" else 0
    start, stop = first[axis][1], last[axis][1]
    if start is None or stop is None:
        return reference
    span = _moved_span(min(start, stop), max(start, stop), move)
    if span is None:
        return None
    if start > stop:
        span = (span[1], span[0])
    texts = [_end_text(first, axis, span[0]), _end_text(last, axis, span[1])]
    return ":".join(texts) if last_text else texts[0]


def _move_operand(
    value: str, move: CellMove, sheet: str | None, lost: list[str], table: str | None = None
) -> str:
    if value.startswith(":"):
        return ":" + _move_function_reference(value[1:], move, sheet)
    if value.upper().endswith("#REF!"):
        return value
    prefix, _, reference = value.rpartition("!")
    if prefix.lstrip("'").startswith("["):
        return value
    if "[" in value:
        return _move_table_reference(value, move, lost, table)
    # A quoted sheet name may hold "!"; anything else with two is a form this doesn't move.
    if "!" in prefix and not (prefix.startswith("'") and prefix.endswith("'")):
        raise UnmovableFormulaError(f"uses the reference {value[:100]!r}, which can't be moved")
    if not _REFERENCE.match(reference) or _end(reference.partition(":")[0]) is None:
        return value
    if not _on_moved_sheet(prefix, move, sheet, value):
        return value
    moved = move_range(reference, move)
    if moved is None:
        lost.append(value)
        return f"{prefix}!#REF!" if prefix else "#REF!"
    return f"{prefix}!{moved}" if prefix else moved


def _move_function_start(value: str, move: CellMove, sheet: str | None) -> str:
    match = _RANGE_TO_FUNCTION.match(value)
    if match is None:
        return value
    return f"{_move_function_reference(match[1], move, sheet)}:{match[2]}"


def _move_function_reference(value: str, move: CellMove, sheet: str | None) -> str:
    """Moves the cell at one end of a range whose other end is a function, such as A1:INDEX(."""
    lost: list[str] = []
    moved = _move_operand(value, move, sheet, lost)
    if lost:
        raise UnmovableFormulaError(f"uses {value[:100]!r} in a range the move would delete")
    return moved


def _move_table_reference(value: str, move: CellMove, lost: list[str], owner: str | None) -> str:
    if not move.removed_table_columns:
        return value
    table = value.split("[", 1)[0] or owner
    if not table:
        raise UnmovableFormulaError(f"uses {value[:100]!r} without naming its table")
    removed = move.removed_table_columns.get(table.casefold(), frozenset())
    columns = {
        _TABLE_ESCAPE.sub(r"\1", item).lstrip("@").casefold()
        for item in _TABLE_ITEM.findall(value)
        if not item.startswith("#")
    }
    if columns & removed:
        lost.append(value)
        return "#REF!"
    return value


def _on_moved_sheet(prefix: str, move: CellMove, sheet: str | None, value: str) -> bool:
    if not prefix:
        if sheet is None:
            raise UnmovableFormulaError(f"uses {value[:100]!r} without a sheet name")
        return sheet.casefold() == move.sheet.casefold()
    sheets = _sheet_names(prefix)
    if len(sheets) != 1:
        # A reference across sheets depends on their order, which the formula doesn't hold.
        raise UnmovableFormulaError(f"uses {value[:100]!r}, a reference across several sheets")
    return sheets[0].casefold() == move.sheet.casefold()


type _Axis = tuple[str, int | None]


def _end(text: str) -> tuple[_Axis, _Axis] | None:
    """Parses one end of a reference into (column, row), each an absolute marker and position."""
    from openpyxl.utils.cell import column_index_from_string

    if match := _CELL_END.match(text):
        column, row = column_index_from_string(match[2].upper()), int(match[4])
        ends = ((match[1], column), (match[3], row))
    elif match := _COLUMN_END.match(text):
        ends = ((match[1], column_index_from_string(match[2].upper())), ("", None))
    elif match := _ROW_END.match(text):
        ends = (("", None), (match[1], int(match[2])))
    else:
        return None
    (_, column), (_, row) = ends
    if column is not None and not 1 <= column <= MAX_COLUMNS:
        return None
    if row is not None and not 1 <= row <= MAX_ROWS:
        return None
    return ends


def _end_text(end: tuple[_Axis, _Axis], axis: int, position: int) -> str:
    from openpyxl.utils.cell import get_column_letter

    axes = list(end)
    axes[axis] = (axes[axis][0], position)
    (column_marker, column), (row_marker, row) = axes
    text = "" if column is None else f"{column_marker}{get_column_letter(column)}"
    return text + ("" if row is None else f"{row_marker}{row}")


def _moved_span(low: int, high: int, move: CellMove) -> tuple[int, int] | None:
    """Returns the span's positions after the move, or None when the move deletes all of it."""
    limit = MAX_ROWS if move.axis == "row" else MAX_COLUMNS
    if not move.delete:
        low, high = (
            position + move.count if position >= move.at else position for position in (low, high)
        )
        # Cells pushed past the sheet's edge are gone; a range ending there stops at the edge.
        return None if low > limit else (low, min(high, limit))
    last = move.at + move.count - 1
    if move.at <= low and high <= last:
        return None
    low = low if low < move.at else move.at if low <= last else low - move.count
    high = high if high < move.at else move.at - 1 if high <= last else high - move.count
    return low, high
