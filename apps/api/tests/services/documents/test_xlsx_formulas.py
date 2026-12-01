# apps/api/tests/services/documents/test_xlsx_formulas.py

"""Formula references follow rows and columns inserted or deleted on a sheet."""

import pytest

from services.documents.xlsx_formulas import (
    CellMove,
    MovedFormula,
    UnmovableFormulaError,
    move_references,
)


def _insert_rows(at: int, count: int, sheet: str = "Data") -> CellMove:
    return CellMove(sheet=sheet, axis="row", at=at, count=count, delete=False)


def test_insert_moves_relative_and_absolute_references_at_or_below_it() -> None:
    moved = move_references(
        "=SUM(B2:B9)+$C$10+B1+SUM(B6:INDEX(B:B,9))", _insert_rows(5, 2), sheet="Data"
    )

    # A range the insert falls inside grows; references above it stay.
    assert moved == MovedFormula("=SUM(B2:B11)+$C$12+B1+SUM(B8:INDEX(B:B,9))")


def test_insert_above_a_range_leaves_a_total_below_it_pointing_at_the_same_cells() -> None:
    assert move_references("=SUM(B2:B9)", _insert_rows(10, 1), sheet="Data").formula == (
        "=SUM(B2:B9)"
    )


def test_whole_rows_and_columns_move_only_along_their_own_axis() -> None:
    move = CellMove(sheet="Data", axis="column", at=2, count=1, delete=False)

    assert move_references("=SUM(3:5)+SUM($C:D)", move, sheet="Data").formula == (
        "=SUM(3:5)+SUM($D:E)"
    )


def test_only_references_to_the_moved_sheet_move() -> None:
    moved = move_references("=Data!B5+'Other Sheet'!B5+B5", _insert_rows(5, 1), sheet="Summary")

    assert moved.formula == "=Data!B6+'Other Sheet'!B5+B5"


def test_delete_turns_references_inside_the_block_into_ref_errors() -> None:
    move = CellMove(sheet="Data", axis="row", at=4, count=3, delete=True)

    moved = move_references("=Data!B5+SUM(Data!B2:B10)+Data!B8+SUM(B4:B6)", move, sheet="Data")

    assert moved == MovedFormula(
        "=Data!#REF!+SUM(Data!B2:B7)+Data!B5+SUM(#REF!)", ("Data!B5", "B4:B6")
    )


def test_defined_name_values_move_and_need_a_sheet_name() -> None:
    move = CellMove(sheet="Data", axis="row", at=3, count=1, delete=True)

    assert move_references("=Data!$B$2:$B$9", move, sheet=None).formula == "=Data!$B$2:$B$8"
    # A name used in a formula isn't a reference, so it stays as written.
    assert move_references("=Sales*2", move, sheet="Data").formula == "=Sales*2"
    with pytest.raises(UnmovableFormulaError, match="without a sheet name"):
        move_references("=$B$2:$B$9", move, sheet=None)


def test_a_deleted_table_column_turns_its_structured_references_into_ref_errors() -> None:
    move = CellMove(
        sheet="Data",
        axis="column",
        at=3,
        count=1,
        delete=True,
        removed_table_columns={"orders": frozenset({"tax"})},
    )

    moved = move_references("=SUM(Orders[Amount])+Orders[[#This Row],[Tax]]", move, sheet="Summary")

    assert moved == MovedFormula("=SUM(Orders[Amount])+#REF!", ("Orders[[#This Row],[Tax]]",))


def test_refuses_references_across_several_sheets() -> None:
    with pytest.raises(UnmovableFormulaError, match="across several sheets"):
        move_references("=SUM(Q1:Q4!B5)", _insert_rows(5, 1, sheet="Q2"), sheet="Summary")


def test_refuses_a_formula_the_tokeniser_cannot_read() -> None:
    with pytest.raises(UnmovableFormulaError, match="can read"):
        move_references('="unclosed', _insert_rows(5, 1), sheet="Data")
