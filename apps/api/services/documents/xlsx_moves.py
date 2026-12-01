# apps/api/services/documents/xlsx_moves.py

"""Row and column inserts and deletes on a loaded worksheet. Runs only inside the document worker.

openpyxl moves cells but nothing that records a cell position, so this moves
the sheet's cells and everything else on the sheet that names a position: row
and column sizes, merged ranges, links, array formula ranges, tables,
conditional formats, dropdowns, the filter, frozen panes, print settings, page
breaks, and drawing anchors. The editor rewrites formulas with
`move_references`. Anything this can't move refuses the operation.
"""

from operator import itemgetter
from typing import Any

from services.documents.editing import OperationError
from services.documents.reading import name
from services.documents.xlsx_formulas import CellMove, move_range
from services.documents.xlsx_model import MAX_COLUMNS, MAX_ROWS
from services.documents.xlsx_preservation import Corners, Marker


def removed_table_columns(sheet: Any, move: CellMove) -> dict[str, frozenset[str]]:
    """Maps each table a column delete cuts through to the column names it removes, casefolded."""
    if not move.delete or move.axis != "column":
        return {}
    removed = {}
    for table in sheet.tables.values():
        min_col, _, max_col, _ = _bounds(table.ref)
        columns = _column_names(sheet, table)
        names = frozenset(
            columns[position - min_col].casefold()
            for position in range(max(min_col, move.at), min(max_col, _last(move)) + 1)
            if position - min_col < len(columns)
        )
        if names:
            removed[table.displayName.casefold()] = names
    return removed


def check_movable(sheet: Any, move: CellMove) -> None:
    """Raises OperationError when the move would push cells off the sheet or can't keep something."""
    _check_edge(sheet, move)
    if sheet._pivots:
        raise OperationError(
            f"{_title(sheet)} has a pivot table, which this edit can't move. Make this change "
            "in Excel, which updates the pivot table too."
        )
    _check_cells(sheet, move)
    _check_filters(sheet, move)
    _check_tables(sheet, move)
    _check_drawings(sheet, move)
    if sheet.scenarios is not None and sheet.scenarios.scenario:
        raise OperationError(
            f"{_title(sheet)} has what-if scenarios, which this edit can't move. Make this "
            "change in Excel instead."
        )


def move_layout(sheet: Any, move: CellMove) -> None:
    """Moves the sheet's cells and every position recorded on the sheet. Run check_movable first."""
    _move_cells(sheet, move)
    _move_merges(sheet, move)
    _move_tables(sheet, move)
    _move_rule_ranges(sheet, move)
    _move_dimensions(sheet, move)
    _move_view_and_print(sheet, move)
    for item in [*sheet._charts, *sheet._images]:
        _move_anchor(item, move)


def move_anchor(edit_as: str | None, corners: Corners, move: CellMove) -> Corners:
    """Returns a drawing anchor's corners after the move, as Excel moves them.

    `edit_as` is the anchor's setting: "absolute" stays put, and "oneCell"
    moves with its top-left cell but keeps its span, so rows inserted inside a
    picture don't stretch it. A corner inside a deleted block moves to the
    start of the block.
    """
    start, end = corners
    if edit_as == "absolute":
        return corners
    moved = _moved_marker(start, move)
    if end is None:
        return moved, None
    if edit_as == "oneCell":
        column, column_offset, row, row_offset = end
        return moved, (
            column + moved[0] - start[0],
            column_offset,
            row + moved[2] - start[2],
            row_offset,
        )
    return moved, _moved_marker(end, move)


def _moved_marker(marker: Marker, move: CellMove) -> Marker:
    column, column_offset, row, row_offset = marker
    if move.axis == "row":
        row, row_offset = _moved_index(row, row_offset, move)
    else:
        column, column_offset = _moved_index(column, column_offset, move)
    return column, column_offset, row, row_offset


def _moved_position(position: int, move: CellMove) -> int | None:
    """Returns a 1-based row or column number after the move, or None when the move deletes it."""
    if position < move.at:
        return position
    if not move.delete:
        return position + move.count
    return None if position <= _last(move) else position - move.count


def _moved_index(index: int, offset: int, move: CellMove) -> tuple[int, int]:
    moved = _moved_position(index + 1, move)
    return (move.at - 1, 0) if moved is None else (moved - 1, offset)


def _last(move: CellMove) -> int:
    return move.at + move.count - 1


def _check_edge(sheet: Any, move: CellMove) -> None:
    limit = MAX_ROWS if move.axis == "row" else MAX_COLUMNS
    if move.delete:
        if _last(move) > limit:
            raise OperationError(f"The {move.axis}s to delete run past the edge of the sheet.")
        return
    key = 0 if move.axis == "row" else 1
    furthest = max((position[key] for position in sheet._cells), default=0)
    if furthest >= move.at and furthest + move.count > limit:
        raise OperationError(f"Inserting would push cells past the edge of {_title(sheet)}.")


def _check_cells(sheet: Any, move: CellMove) -> None:
    from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

    for cell in sheet._cells.values():
        value = cell.value
        if isinstance(value, DataTableFormula):
            raise OperationError(
                f"{_title(sheet)}!{cell.coordinate} holds a what-if data table, which this edit "
                "can't move. Make this change in Excel instead."
            )
        if isinstance(value, ArrayFormula) and value.ref and _cut(_span(value.ref, move), move):
            raise OperationError(
                f"The move would change part of the array formula at {_title(sheet)}!"
                f"{value.ref}. Insert or delete outside it."
            )


def _check_filters(sheet: Any, move: CellMove) -> None:
    filters = [("the sheet's filter", sheet.auto_filter)] + [
        (f"table {name(table.displayName)!r}", table.autoFilter) for table in sheet.tables.values()
    ]
    sorted_tables = [
        (f"table {name(table.displayName)!r}", table.ref)
        for table in sheet.tables.values()
        if table.sortState is not None
    ]
    applied = [
        (label, auto_filter.ref)
        for label, auto_filter in filters
        if auto_filter is not None
        and auto_filter.ref
        and (auto_filter.filterColumn or auto_filter.sortState is not None)
    ]
    for label, ref in applied + sorted_tables:
        if _span(ref, move)[1] >= move.at:
            raise OperationError(
                f"{label} on {_title(sheet)} is filtered or sorted, which this edit can't move. "
                "Clear the filter and sort in Excel first, or make this change there."
            )


def _check_tables(sheet: Any, move: CellMove) -> None:
    if not move.delete:
        return
    for table in sheet.tables.values():
        label = f"table {name(table.displayName)!r}"
        low, high = _span(table.ref, move)
        if move.axis == "column":
            if move.at <= low and high <= _last(move):
                raise OperationError(
                    f"Deleting these columns would remove {label}. Delete fewer columns, or "
                    "remove the table in Excel."
                )
            continue
        headers, totals = _header_rows(table), table.totalsRowCount or 0
        if headers and move.at <= low <= _last(move):
            raise OperationError(
                f"Deleting these rows would remove the header row of {label}. Delete only its "
                "data rows, or remove the table in Excel."
            )
        if totals and move.at <= high <= _last(move):
            raise OperationError(
                f"Deleting these rows would remove the totals row of {label}. Delete only its "
                "data rows."
            )
        removed = max(0, min(high, _last(move)) - max(low, move.at) + 1)
        if high - low + 1 - removed - headers - totals < 1:
            raise OperationError(f"Deleting these rows would leave {label} with no data rows.")


def _check_drawings(sheet: Any, move: CellMove) -> None:
    """Refuses a delete that would shrink a chart or picture to nothing."""
    if not move.delete:
        return
    for item in [*sheet._charts, *sheet._images]:
        anchor = item.anchor
        end = getattr(anchor, "to", None)
        if end is None or getattr(anchor, "editAs", None) in {"absolute", "oneCell"}:
            continue
        start = anchor._from
        first, last = (start.row, end.row) if move.axis == "row" else (start.col, end.col)
        if move.at <= first + 1 and last + 1 <= _last(move):
            kind = "picture" if item in sheet._images else "chart"
            raise OperationError(
                f"Deleting these {move.axis}s would remove the {kind} at {_title(sheet)}!"
                f"{_marker_cell(start)}. Move it first, or delete fewer {move.axis}s."
            )


def _move_cells(sheet: Any, move: CellMove) -> None:
    """Moves cell objects with their values, styles, comments, and links.

    openpyxl's own insert fills the used area with empty cells first, so cells
    are moved directly instead.
    """
    from openpyxl.worksheet.formula import ArrayFormula

    key = 0 if move.axis == "row" else 1
    start, offset = move.at, move.count
    if move.delete:
        for position in [
            position for position in sheet._cells if move.at <= position[key] <= _last(move)
        ]:
            del sheet._cells[position]
        start, offset = _last(move) + 1, -move.count
    moving = sorted(
        (position for position in sheet._cells if position[key] >= start),
        key=itemgetter(key),
        reverse=offset > 0,
    )
    rows, columns = (offset, 0) if move.axis == "row" else (0, offset)
    for row, column in moving:
        sheet._move_cell(row, column, rows, columns)
    for cell in sheet._cells.values():
        if cell.hyperlink is not None:
            cell.hyperlink.ref = cell.coordinate
        if isinstance(cell.value, ArrayFormula) and cell.value.ref:
            cell.value.ref = move_range(cell.value.ref, move) or cell.coordinate


def _move_merges(sheet: Any, move: CellMove) -> None:
    """Merges each range again where it now lies, with placeholder cells for any new rows."""
    from openpyxl.cell.cell import MergedCell

    for merged in list(sheet.merged_cells.ranges):
        moved = move_range(merged.coord, move)
        sheet.merged_cells.remove(merged)
        if moved is None:
            continue
        min_col, min_row, _, _ = _bounds(moved)
        if isinstance(sheet._cells.get((min_row, min_col)), MergedCell):
            # A delete removed the top-left cell, so a placeholder now starts the range.
            del sheet._cells[(min_row, min_col)]
        sheet.merge_cells(moved)


def _move_tables(sheet: Any, move: CellMove) -> None:
    for table in sheet.tables.values():
        min_col, min_row, max_col, _ = _bounds(table.ref)
        if move.axis == "column" and table.tableColumns:
            kept = [
                column
                for position, column in enumerate(table.tableColumns, start=min_col)
                if _moved_position(position, move) is not None
            ]
            table.tableColumns = kept
        if move.axis == "column" and not move.delete and min_col < move.at <= max_col:
            _add_table_columns(sheet, table, min_row, move)
        table.ref = move_range(table.ref, move)
        if table.autoFilter is not None and table.autoFilter.ref:
            table.autoFilter.ref = move_range(table.autoFilter.ref, move)


def _add_table_columns(sheet: Any, table: Any, header_row: int, move: CellMove) -> None:
    """Adds a column to the table for each inserted column, named as Excel names them."""
    from openpyxl.worksheet.table import TableColumn

    min_col = _bounds(table.ref)[0]
    taken = {column.casefold() for column in _column_names(sheet, table)}
    next_id = max((column.id for column in table.tableColumns), default=0) + 1
    number = 1
    for offset in range(move.count):
        while f"Column{number}".casefold() in taken:
            number += 1
        column_name = f"Column{number}"
        taken.add(column_name.casefold())
        if table.tableColumns:
            position = move.at - min_col + offset
            table.tableColumns.insert(position, TableColumn(id=next_id + offset, name=column_name))
        if _header_rows(table):
            # Cells have moved already, so the new column sits at `at`.
            sheet.cell(header_row, move.at + offset).value = column_name


def _move_rule_ranges(sheet: Any, move: CellMove) -> None:
    """Moves conditional format and dropdown ranges, dropping any the delete removes."""
    from openpyxl.worksheet.cell_range import MultiCellRange

    formats = sheet.conditional_formatting
    moved_formats: dict[Any, list[Any]] = {}
    for formatting, rules in formats._cf_rules.items():
        ranges = _moved_ranges(formatting.sqref, move)
        if ranges:
            formatting.sqref = MultiCellRange(" ".join(ranges))
            moved_formats.setdefault(formatting, []).extend(rules)
    formats._cf_rules.clear()
    formats._cf_rules.update(moved_formats)
    validations = sheet.data_validations.dataValidation
    for validation in list(validations):
        ranges = _moved_ranges(validation.sqref, move)
        if ranges:
            validation.sqref = MultiCellRange(" ".join(ranges))
        else:
            validations.remove(validation)


def _move_dimensions(sheet: Any, move: CellMove) -> None:
    """Moves row heights or column widths, with hidden and outline settings."""
    from openpyxl.utils.cell import column_index_from_string, get_column_letter

    if move.axis == "row":
        rows = list(sheet.row_dimensions.items())
        sheet.row_dimensions.clear()
        for index, dimension in rows:
            moved = _moved_position(index, move)
            if moved is not None:
                dimension.index = moved
                sheet.row_dimensions[moved] = dimension
        breaks = sheet.row_breaks
    else:
        columns = list(sheet.column_dimensions.values())
        sheet.column_dimensions.clear()
        for dimension in columns:
            dimension.reindex()
            span = move_range(
                f"{get_column_letter(dimension.min)}:{get_column_letter(dimension.max)}", move
            )
            if span is None:
                continue
            first, _, last = span.partition(":")
            dimension.min, dimension.max = (
                column_index_from_string(first),
                column_index_from_string(last),
            )
            dimension.index = first
            sheet.column_dimensions[first] = dimension
        breaks = sheet.col_breaks
    kept = []
    for page_break in breaks.brk:
        moved = _moved_position(page_break.id, move)
        if moved is not None:
            page_break.id = moved
            kept.append(page_break)
    breaks.brk = kept


def _move_view_and_print(sheet: Any, move: CellMove) -> None:
    """Moves frozen panes, the filter, the print area, and print titles."""
    from openpyxl.worksheet.print_settings import ColRange, RowRange

    if sheet.freeze_panes:
        sheet.freeze_panes = _moved_split(sheet.freeze_panes, move)
    if sheet.auto_filter.ref:
        sheet.auto_filter.ref = move_range(sheet.auto_filter.ref, move)
    areas = [cell_range.coord for cell_range in sheet._print_area.sorted()]
    if areas:
        sheet.print_area = [moved for area in areas if (moved := move_range(area, move))] or None
    if move.axis == "row" and sheet._print_rows:
        moved = move_range(str(sheet._print_rows), move)
        sheet._print_rows = RowRange(moved) if moved else None
    if move.axis == "column" and sheet._print_cols:
        moved = move_range(str(sheet._print_cols), move)
        sheet._print_cols = ColRange(moved) if moved else None


def _move_anchor(item: Any, move: CellMove) -> None:
    """Moves a chart or picture with its cells, as its anchor's setting allows."""
    anchor = item.anchor
    if isinstance(anchor, str):
        # A chart this edit added is anchored to a cell until it's saved.
        item.anchor = _moved_cell(anchor, move)
        return
    start, end = getattr(anchor, "_from", None), getattr(anchor, "to", None)
    if start is None:
        return
    corners = (
        (start.col, start.colOff, start.row, start.rowOff),
        (end.col, end.colOff, end.row, end.rowOff) if end is not None else None,
    )
    moved = move_anchor(getattr(anchor, "editAs", None), corners, move)
    for marker, position in zip((start, end), moved, strict=True):
        if marker is not None and position is not None:
            marker.col, marker.colOff, marker.row, marker.rowOff = position


def _moved_cell(coordinate: str, move: CellMove) -> str:
    """Returns the cell a corner at `coordinate` moves to, as for a drawing anchor."""
    from openpyxl.utils.cell import (
        column_index_from_string,
        coordinate_from_string,
        get_column_letter,
    )

    letters, row = coordinate_from_string(coordinate)
    marker = (column_index_from_string(letters) - 1, 0, row - 1, 0)
    column, _, row, _ = _moved_marker(marker, move)
    return f"{get_column_letter(column + 1)}{row + 1}"


def _moved_split(top_left: str, move: CellMove) -> str:
    """Returns the first unfrozen cell after the move.

    The frozen rows or columns grow or shrink like a range, so rows inserted
    at the first unfrozen row stay unfrozen.
    """
    from openpyxl.utils.cell import (
        column_index_from_string,
        coordinate_from_string,
        get_column_letter,
    )

    letters, row = coordinate_from_string(top_left)
    column = column_index_from_string(letters)
    first = row if move.axis == "row" else column
    frozen = first - 1
    if not move.delete:
        first += move.count if move.at <= frozen else 0
    else:
        first -= max(0, min(frozen, _last(move)) - move.at + 1)
    row, column = (first, column) if move.axis == "row" else (row, first)
    return f"{get_column_letter(column)}{row}"


def _moved_ranges(ranges: Any, move: CellMove) -> list[str]:
    return [
        moved for cell_range in ranges.sorted() if (moved := move_range(cell_range.coord, move))
    ]


def _cut(span: tuple[int, int], move: CellMove) -> bool:
    """True when the move changes a block's size without removing all of it."""
    low, high = span
    if not move.delete:
        return low < move.at <= high
    overlaps = move.at <= high and low <= _last(move)
    return overlaps and not (move.at <= low and high <= _last(move))


def _span(reference: str, move: CellMove) -> tuple[int, int]:
    """Returns a range's first and last position along the move's axis."""
    min_col, min_row, max_col, max_row = _bounds(reference)
    return (min_row, max_row) if move.axis == "row" else (min_col, max_col)


def _bounds(reference: str) -> tuple[int, int, int, int]:
    from openpyxl.utils.cell import range_boundaries

    min_col, min_row, max_col, max_row = range_boundaries(reference)
    return min_col or 1, min_row or 1, max_col or MAX_COLUMNS, max_row or MAX_ROWS


def _column_names(sheet: Any, table: Any) -> list[str]:
    """Returns the table's column names, from its header cells when it has none saved yet."""
    if table.tableColumns:
        return [column.name for column in table.tableColumns]
    min_col, min_row, max_col, _ = _bounds(table.ref)
    return [str(sheet.cell(min_row, column).value or "") for column in range(min_col, max_col + 1)]


def _header_rows(table: Any) -> int:
    return 0 if table.headerRowCount == 0 else 1


def _marker_cell(marker: Any) -> str:
    from openpyxl.utils.cell import get_column_letter

    return f"{get_column_letter(marker.col + 1)}{marker.row + 1}"


def _title(sheet: Any) -> str:
    return name(sheet.title)
