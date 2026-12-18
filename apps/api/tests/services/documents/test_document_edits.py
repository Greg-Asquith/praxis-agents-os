# apps/api/tests/services/documents/test_document_edits.py

"""Document edits in the worker: formatting, references, and refusals that keep content."""

import io
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import TypeAdapter

from services import documents
from services.documents.operations.presentation import PresentationOperation
from services.documents.operations.word import WordOperation
from services.documents.operations.workbook import WorkbookOperation
from services.documents.worker import DocumentRequestError, DocumentWorkerPool
from tests.support.office_documents import (
    PNG_PIXEL,
    SHAPE_ANCHOR,
    excel_style_workbook,
    memo_document,
    picture_presentation,
    report_presentation,
    report_workbook,
    rewrite_package,
    sales_workbook,
)

_ADAPTERS = {
    "pptx": TypeAdapter(list[PresentationOperation]),
    "xlsx": TypeAdapter(list[WorkbookOperation]),
    "docx": TypeAdapter(list[WordOperation]),
}
_DEFAULT_DECK = Path(documents.__file__).parent / "templates" / "default.pptx"
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"


async def _edit(
    pool: DocumentWorkerPool,
    document_format: str,
    data: bytes,
    operations: list[dict[str, Any]],
    *,
    max_cells: int = 1_500_000,
    images: list[bytes] | None = None,
) -> tuple[dict[str, Any], bytes]:
    validated = _ADAPTERS[document_format].validate_python(operations)
    dumped = [item.model_dump(mode="json", exclude_none=True) for item in validated]
    for item in dumped:
        # The tool swaps image File references for attachment positions.
        if item.pop("image_file_id", None) is not None:
            item["image"] = 0
    result = await pool.run(
        "edit",
        document_format=document_format,
        data=data,
        attachments=images or [],
        args={
            "operations": dumped,
            "max_chars": 60_000,
            "source_ref": "file:source/revision:base",
            "author": "Report Agent",
            "max_cells": max_cells,
        },
    )
    assert result.data is not None
    return result.value, result.data


async def test_deck_replacement_across_runs_takes_the_first_runs_formatting(
    pool: DocumentWorkerPool,
) -> None:
    from pptx import Presentation

    _, output = await _edit(
        pool,
        "pptx",
        report_presentation(),
        [{"op": "replace_text", "find": "up 12", "replace": "rose 15"}],
    )

    slide = Presentation(io.BytesIO(output)).slides[0]
    runs = slide.placeholders[1].text_frame.paragraphs[0].runs
    assert [run.text for run in runs] == ["Revenue rose 15", "%"]
    assert runs[0].font.bold is None
    assert runs[1].font.bold is True
    assert runs[1].font.size.pt == 20


async def test_word_replacement_across_runs_takes_the_first_runs_formatting(
    pool: DocumentWorkerPool,
) -> None:
    from docx import Document

    _, output = await _edit(
        pool,
        "docx",
        memo_document(body_text="Plain "),
        [{"op": "replace_text", "find": "n bo", "replace": "n, BO"}],
    )

    paragraph = Document(io.BytesIO(output)).paragraphs[1]
    texts = [(run.text, run.bold) for run in paragraph.runs if run.text]
    assert texts == [("Plain, BO", None), ("ld", True)]


async def test_duplicate_slide_shares_images_and_refuses_charts(pool: DocumentWorkerPool) -> None:
    from pptx import Presentation

    data = picture_presentation()
    picture_id, chart_id = (slide.slide_id for slide in Presentation(io.BytesIO(data)).slides)

    result, output = await _edit(
        pool, "pptx", data, [{"op": "duplicate_slide", "slide_id": picture_id}]
    )

    slides = list(Presentation(io.BytesIO(output)).slides)
    copy = slides[1]
    assert copy.slide_id == result["changes"][0]["slide_id"]
    assert copy.shapes[0].image.blob == slides[0].shapes[0].image.blob
    with pytest.raises(DocumentRequestError, match=r"operations\[0\].*can't be copied"):
        await _edit(pool, "pptx", data, [{"op": "duplicate_slide", "slide_id": chart_id}])


async def test_workbook_charts_and_pictures_survive_two_edits(pool: DocumentWorkerPool) -> None:
    from openpyxl import load_workbook

    _, first = await _edit(
        pool, "xlsx", report_workbook(), [_write("Data", "B2", 5), _write("Notes", "A1", "n")]
    )
    _, second = await _edit(pool, "xlsx", first, [_write("Data", "B3", 6)])

    column, area = _xml_parts(second, "xl/charts/chart")
    assert [f.text for f in column.iter(f"{_C}f")] == [
        "'Data'!B1",
        "'Data'!$A$2:$A$3",
        "'Data'!$B$2:$B$3",
    ]
    assert _texts(column.find(f"{_C}chart/{_C}title")) == ["Sales by month"]
    # openpyxl reads an area chart without its axes, so the editor gives them back.
    assert _texts(area.find(f"{_C}chart/{_C}plotArea/{_C}valAx/{_C}title")) == ["Sales"]
    [drawing, _] = _xml_parts(second, "xl/drawings/drawing")
    start = drawing.find(f"{_XDR}oneCellAnchor/{_XDR}pic/../{_XDR}from")
    assert (start.findtext(f"{_XDR}col"), start.findtext(f"{_XDR}row")) == ("0", "5")
    with zipfile.ZipFile(io.BytesIO(second)) as archive:
        assert [archive.read(part) for part in archive.namelist() if "media/" in part] == [
            PNG_PIXEL
        ]
    workbook = load_workbook(io.BytesIO(second))
    assert workbook["Data"].tables["Months"].ref == "A1:B3"
    assert workbook["Data"].defined_names["Total"].attr_text == "Data!$B$4"


async def test_excel_charts_keep_the_settings_openpyxl_does_not_carry(
    pool: DocumentWorkerPool,
) -> None:
    _, first = await _edit(pool, "xlsx", excel_style_workbook(), [_write("Notes", "A1", "n")])
    _, second = await _edit(pool, "xlsx", first, [_write("Data", "B2", 5)])

    [chart] = _xml_parts(second, "xl/charts/chart")
    assert chart.find(f"{_C}roundedCorners").get("val") == "0"
    assert chart.find(f"{_C}chart/{_C}plotArea/{_C}spPr") is not None
    # The title stays automatic, and no empty run comes back as the text "None".
    assert chart.find(f"{_C}chart/{_C}title/{_C}tx") is None
    assert _texts(chart) == []
    [drawing] = _xml_parts(second, "xl/drawings/drawing")
    picture = drawing.find(f"{_XDR}twoCellAnchor/{_XDR}pic")
    assert picture.find(f"{_XDR}nvPicPr/{_XDR}cNvPr").get("descr") == "Company logo"
    assert picture.find(f"{_XDR}spPr/{_A}prstGeom/{_XDR}avLst") is None


async def test_drawings_outside_the_qualified_set_are_refused_before_loading(
    pool: DocumentWorkerPool,
) -> None:
    with pytest.raises(DocumentRequestError, match=r"has shapes, .*Sheets with drawings: Data"):
        await _edit(pool, "xlsx", excel_style_workbook(SHAPE_ANCHOR), [_write("Notes", "A1", 1)])


async def test_chart_content_the_save_would_drop_fails_the_edit(pool: DocumentWorkerPool) -> None:
    labels_from_cells = (
        '<c:ext uri="{02D57815-91ED-43cb-92C2-25804820EDAC}" '
        'xmlns:c15="http://schemas.microsoft.com/office/drawing/2012/chart">'
        "<c15:datalabelsRange><c15:f>Data!$A$2:$A$3</c15:f></c15:datalabelsRange></c:ext>"
    )

    def rewrite(name: str, content: bytes) -> bytes:
        if name != "xl/charts/chart1.xml":
            return content
        return content.replace(
            b"</c:ext></c:extLst></c:ser>",
            b"</c:ext>" + labels_from_cells.encode() + b"</c:extLst></c:ser>",
        )

    data = rewrite_package(excel_style_workbook(), rewrite)

    with pytest.raises(
        DocumentRequestError,
        match=r"^Saving would change or remove the chart at Data!D2\. Nothing was saved\.$",
    ):
        await _edit(pool, "xlsx", data, [_write("Notes", "A1", 1)])


def _write(sheet: str, anchor: str, value: Any) -> dict[str, Any]:
    return {"op": "set_cells", "sheet": sheet, "anchor": anchor, "values": [[value]]}


def _xml_parts(data: bytes, prefix: str) -> list[Any]:
    from defusedxml.ElementTree import fromstring

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return [
            fromstring(archive.read(part))
            for part in sorted(archive.namelist())
            if part.startswith(prefix)
        ]


def _texts(element: Any) -> list[str]:
    return [text.text or "" for text in element.iter(f"{_A}t")]


async def test_workbook_above_the_cell_limit_is_refused_before_loading(
    pool: DocumentWorkerPool,
) -> None:
    operations = [{"op": "set_cells", "sheet": "Sales", "anchor": "C1", "values": [[1]]}]

    def utf16(part: str, content: bytes) -> bytes:
        if not part.startswith("xl/worksheets/sheet"):
            return content
        declared = '<?xml version="1.0" encoding="UTF-16"?>' + content.decode()
        return declared.encode("utf-16")

    for data in (sales_workbook(rows=3), rewrite_package(sales_workbook(rows=3), utf16)):
        with pytest.raises(DocumentRequestError, match="more than the 8 cells that edits support"):
            await _edit(pool, "xlsx", data, operations, max_cells=8)


async def test_formula_naming_a_missing_sheet_fails(pool: DocumentWorkerPool) -> None:
    operations = [
        {"op": "set_cells", "sheet": "Sales", "anchor": "C2", "values": [["=B2*2"]]},
        {"op": "set_cells", "sheet": "Sales", "anchor": "C3", "values": [["=Budget!B3"]]},
    ]

    with pytest.raises(DocumentRequestError, match=r"operations\[1\]: Sales!C3 .*'Budget'"):
        await _edit(pool, "xlsx", sales_workbook(), operations)


async def test_sheet_references_follow_a_rename_and_block_deleting_a_used_sheet(
    pool: DocumentWorkerPool,
) -> None:
    from openpyxl import load_workbook

    data = sales_workbook()
    reference = [{"op": "set_cells", "sheet": "Notes", "anchor": "A1", "values": [["=Sales!B2"]]}]

    _, output = await _edit(
        pool,
        "xlsx",
        data,
        [*reference, {"op": "rename_sheet", "sheet": "Sales", "name": "Q1 Sales"}],
    )

    assert load_workbook(io.BytesIO(output))["Notes"]["A1"].value == "='Q1 Sales'!B2"
    with pytest.raises(DocumentRequestError, match=r"operations\[1\] \(delete_sheet\)"):
        await _edit(pool, "xlsx", data, [*reference, {"op": "delete_sheet", "sheet": "Sales"}])

    # openpyxl would number a title that differs only in case.
    result, output = await _edit(
        pool, "xlsx", data, [*reference, {"op": "rename_sheet", "sheet": "Sales", "name": "sales"}]
    )
    workbook = load_workbook(io.BytesIO(output))
    assert workbook.sheetnames == ["sales", "Notes"]
    assert workbook["Notes"]["A1"].value == "=sales!B2"
    assert result["changes"][1]["sheet"] == "sales"


async def test_table_headers_must_stay_in_step_with_their_columns(
    pool: DocumentWorkerPool,
) -> None:
    from openpyxl.worksheet.table import Table

    def build(workbook: Any) -> None:
        sheet = workbook.active
        sheet.title = "Data"
        for row in (["Amount"], [5]):
            sheet.append(row)
        sheet["C1"] = "=SUM(Revenue[Amount])"
        sheet.add_table(Table(displayName="Revenue", ref="A1:A2"))

    rename_column = [{"op": "set_cells", "sheet": "Data", "anchor": "A1", "values": [["Total"]]}]
    with pytest.raises(DocumentRequestError, match=r"operations\[0\].*column name.*'Revenue'"):
        await _edit(pool, "xlsx", _workbook(build), rename_column)

    new_table = [
        {"op": "set_cells", "sheet": "Data", "anchor": "E1", "values": [["Region"], ["North"]]},
        {"op": "add_table", "sheet": "Data", "name": "Regions", "range": "E1:E2"},
        {"op": "set_cells", "sheet": "Data", "anchor": "E1", "values": [[None]]},
    ]
    with pytest.raises(DocumentRequestError, match=r"operations\[2\].*needs text.*'Regions'"):
        await _edit(pool, "xlsx", _workbook(build), new_table)


async def test_workbook_without_calculation_properties_saves_with_recalculation(
    pool: DocumentWorkerPool,
) -> None:
    import re

    from openpyxl import load_workbook

    def drop_calculation(part: str, content: bytes) -> bytes:
        return re.sub(rb"<calcPr[^>]*/>", b"", content) if part == "xl/workbook.xml" else content

    data = rewrite_package(sales_workbook(), drop_calculation)
    assert load_workbook(io.BytesIO(data)).calculation is None

    _, output = await _edit(
        pool, "xlsx", data, [{"op": "set_cells", "sheet": "Notes", "anchor": "A1", "values": [[1]]}]
    )

    workbook = load_workbook(io.BytesIO(output))
    assert (workbook["Notes"]["A1"].value, workbook.calculation.fullCalcOnLoad) == (1, True)


async def test_dropdown_rejects_values_outside_its_list(pool: DocumentWorkerPool) -> None:
    from openpyxl import load_workbook

    operation = {
        "op": "add_data_validation",
        "sheet": "Notes",
        "range": "A1:A5",
        "options": ["Open", "Closed"],
    }

    _, output = await _edit(pool, "xlsx", sales_workbook(), [operation])

    [validation] = load_workbook(io.BytesIO(output))["Notes"].data_validations.dataValidation
    assert (validation.showErrorMessage, validation.errorStyle) == (True, "stop")


async def test_freeze_panes_outside_the_grid_is_refused(pool: DocumentWorkerPool) -> None:
    from openpyxl import load_workbook

    freeze = {"op": "freeze_panes", "sheet": "Notes", "cell": "XFE1"}
    with pytest.raises(DocumentRequestError, match="outside the sheet"):
        await _edit(pool, "xlsx", sales_workbook(), [freeze])

    _, output = await _edit(pool, "xlsx", sales_workbook(), [{**freeze, "cell": "XFD2"}])
    assert load_workbook(io.BytesIO(output))["Notes"].freeze_panes == "XFD2"


async def test_word_edit_refuses_a_stale_paragraph_without_quoting_it(
    pool: DocumentWorkerPool,
) -> None:
    secret = "Confidential body text"
    operations = [{"op": "set_paragraph", "index": 1, "expect_text": "Other", "runs": ["New"]}]

    with pytest.raises(DocumentRequestError) as refused:
        await _edit(pool, "docx", memo_document(body_text=secret), operations)

    assert "doesn't start with expect_text" in refused.value.message
    assert secret not in refused.value.message


def _saved(document: Any) -> bytes:
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def _workbook(build: Callable[[Any], None]) -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    build(workbook)
    return _saved(workbook)


def _sharepoint_workbook(item_target: str = 'Target="itemProps1.xml"') -> bytes:
    """A workbook with the custom XML part and properties SharePoint adds."""
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    link = (
        f'<Relationship Id="rId99" Target="../customXml/item1.xml" Type="{office}/customXml"/>'
        "</Relationships>"
    )
    override = (
        '<Override PartName="/customXml/itemProps1.xml" ContentType="application/vnd.'
        'openxmlformats-officedocument.customXmlProperties+xml"/></Types>'
    )

    def rewrite(part: str, content: bytes) -> bytes:
        if part == "xl/_rels/workbook.xml.rels":
            return content.replace(b"</Relationships>", link.encode())
        if part == "[Content_Types].xml":
            return content.replace(b"</Types>", override.encode())
        return content

    item_rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{office}/customXmlProps" {item_target}/></Relationships>'
    )
    extra = {
        "customXml/item1.xml": b'<?mso-contentType?><p:properties xmlns:p="urn:p">Keep</p:properties>',
        "customXml/itemProps1.xml": b'<ds:datastoreItem xmlns:ds="urn:ds" ds:itemID="{1}"/>',
        "customXml/_rels/item1.xml.rels": item_rels.encode(),
    }
    return rewrite_package(sales_workbook(), rewrite, extra=extra)


_NOTE = {"op": "set_cells", "sheet": "Notes", "anchor": "A1", "values": [["note"]]}


async def test_edits_keep_sharepoint_custom_xml(pool: DocumentWorkerPool) -> None:
    from openpyxl import load_workbook

    data = _sharepoint_workbook()
    _, output = await _edit(pool, "xlsx", data, [_NOTE])
    # The links must survive a second edit of the saved workbook too.
    _, output = await _edit(pool, "xlsx", output, [{**_NOTE, "anchor": "A2"}])

    with (
        zipfile.ZipFile(io.BytesIO(data)) as source,
        zipfile.ZipFile(io.BytesIO(output)) as saved,
    ):
        parts = [part for part in source.namelist() if part.startswith("customXml/")]
        assert {part: saved.read(part) for part in parts} == {
            part: source.read(part) for part in parts
        }
        assert saved.read("xl/_rels/workbook.xml.rels").count(b"/customXml/item1.xml") == 1
        assert saved.read("[Content_Types].xml").count(b"/customXml/itemProps1.xml") == 1
    assert [row[0].value for row in load_workbook(io.BytesIO(output))["Notes"]["A1:A2"]] == [
        "note",
        "note",
    ]


async def test_custom_xml_with_links_an_edit_cannot_restore_is_refused(
    pool: DocumentWorkerPool,
) -> None:
    external = 'Target="https://example.com/props.xml" TargetMode="External"'

    with pytest.raises(DocumentRequestError, match="custom XML data, which editing would remove"):
        await _edit(pool, "xlsx", _sharepoint_workbook(external), [_NOTE])


async def test_merge_over_a_populated_cell_is_refused(pool: DocumentWorkerPool) -> None:
    from openpyxl import load_workbook

    def build(workbook: Any) -> None:
        workbook.active.title = "Data"
        workbook.active.append(["keep", "lost"])

    merge = {"op": "merge_cells", "sheet": "Data", "range": "A1:B1"}
    with pytest.raises(DocumentRequestError, match=r"operations\[0\].*B1 has content"):
        await _edit(pool, "xlsx", _workbook(build), [merge])

    _, output = await _edit(pool, "xlsx", _workbook(build), [{**merge, "range": "A2:B2"}])
    assert "A2:B2" in load_workbook(io.BytesIO(output))["Data"].merged_cells


async def test_append_refuses_a_table_ending_in_a_totals_row(pool: DocumentWorkerPool) -> None:
    from openpyxl.worksheet.table import Table

    def build(workbook: Any) -> None:
        sheet = workbook.active
        sheet.title = "Data"
        for row in (["Amount"], [5], ["=SUBTOTAL(109,[Amount])"]):
            sheet.append(row)
        sheet.add_table(Table(displayName="Totals", ref="A1:A3", totalsRowCount=1))

    with pytest.raises(DocumentRequestError, match="totals row"):
        await _edit(
            pool, "xlsx", _workbook(build), [{"op": "append_rows", "sheet": "Data", "rows": [[7]]}]
        )


async def test_append_extends_a_plain_table_and_its_filter(pool: DocumentWorkerPool) -> None:
    from openpyxl import load_workbook
    from openpyxl.worksheet.table import Table

    table_name = "T" * 1_500

    def build(workbook: Any) -> None:
        sheet = workbook.active
        sheet.title = "Data"
        sheet.append(["Amount"])
        sheet.append([5])
        sheet.add_table(Table(displayName=table_name, ref="A1:A2"))

    result, output = await _edit(
        pool, "xlsx", _workbook(build), [{"op": "append_rows", "sheet": "Data", "rows": [[7]]}]
    )

    table = next(iter(load_workbook(io.BytesIO(output))["Data"].tables.values()))
    assert (table.ref, table.autoFilter.ref) == ("A1:A3", "A1:A3")
    # Uploaded table names stay within the capped identifier contract.
    change = result["changes"][0]
    assert table_name not in change["summary"]
    assert change["tables"] == [table_name[:100]]


async def test_append_writes_under_a_table_that_starts_past_column_a(
    pool: DocumentWorkerPool,
) -> None:
    from openpyxl import load_workbook
    from openpyxl.worksheet.table import Table

    def build(workbook: Any) -> None:
        sheet = workbook.active
        sheet.title = "Data"
        sheet.append([None, "Region", "Amount"])
        sheet.append([None, "North", 5])
        sheet.add_table(Table(displayName="Sales", ref="B1:C2"))

    _, output = await _edit(
        pool,
        "xlsx",
        _workbook(build),
        [{"op": "append_rows", "sheet": "Data", "rows": [["South", 7]]}],
    )

    sheet = load_workbook(io.BytesIO(output))["Data"]
    assert [cell.value for cell in sheet[3]] == [None, "South", 7]
    assert sheet.tables["Sales"].ref == "B1:C3"


async def test_deleting_a_sheet_a_surviving_name_uses_is_refused(pool: DocumentWorkerPool) -> None:
    from openpyxl.workbook.defined_name import DefinedName

    def build(workbook: Any) -> None:
        workbook.active.title = "Data"
        notes = workbook.create_sheet("Notes")
        workbook.defined_names["Total"] = DefinedName("Total", attr_text="Data!$A$1")
        workbook["Data"].defined_names["Local"] = DefinedName("Local", attr_text="Data!$A$2")
        notes["A1"] = "=Total"

    delete = [{"op": "delete_sheet", "sheet": "Data"}]
    with pytest.raises(DocumentRequestError, match=r"delete_sheet.*the name Total still refers"):
        await _edit(pool, "xlsx", _workbook(build), delete)

    # A name local to the deleted sheet goes with it.
    def local_only(workbook: Any) -> None:
        workbook.active.title = "Data"
        workbook.create_sheet("Notes")
        workbook["Data"].defined_names["Local"] = DefinedName("Local", attr_text="Data!$A$2")

    await _edit(pool, "xlsx", _workbook(local_only), delete)


async def test_names_are_checked_as_they_end_and_from_their_sheet(
    pool: DocumentWorkerPool,
) -> None:
    from openpyxl import load_workbook
    from openpyxl.workbook.defined_name import DefinedName

    data = sales_workbook()
    _, output = await _edit(
        pool,
        "xlsx",
        data,
        [
            {"op": "define_name", "name": "Revenue", "refers_to": "Sales!$B$2"},
            {"op": "rename_sheet", "sheet": "Sales", "name": "Q1"},
        ],
    )
    assert load_workbook(io.BytesIO(output)).defined_names["Revenue"].attr_text == "'Q1'!$B$2"

    def local(workbook: Any) -> None:
        workbook.active.title = "Sales"
        workbook.create_sheet("Notes")
        workbook["Sales"].defined_names["LocalOnly"] = DefinedName(
            "LocalOnly", attr_text="Sales!$A$1"
        )

    def write(sheet: str, formula: str) -> list[dict[str, Any]]:
        return [{"op": "set_cells", "sheet": sheet, "anchor": "B1", "values": [[formula]]}]

    with pytest.raises(DocumentRequestError, match="Notes!B1 uses the name 'LocalOnly'"):
        await _edit(pool, "xlsx", _workbook(local), write("Notes", "=LocalOnly"))
    await _edit(pool, "xlsx", _workbook(local), write("Sales", "=LocalOnly"))
    await _edit(pool, "xlsx", _workbook(local), write("Notes", "=Sales!LocalOnly"))


async def test_saved_charts_follow_a_rename_and_block_deleting_their_source(
    pool: DocumentWorkerPool,
) -> None:
    _, renamed = await _edit(
        pool, "xlsx", report_workbook(), [{"op": "rename_sheet", "sheet": "Data", "name": "Q1"}]
    )

    for chart in _xml_parts(renamed, "xl/charts/chart"):
        assert {f.text.split("!")[0] for f in chart.iter(f"{_C}f")} == {"'Q1'"}
    # The area chart on Notes reads Data, so Data can't go; Notes can, with its chart.
    with pytest.raises(DocumentRequestError, match=r"the chart on Notes still refers"):
        await _edit(pool, "xlsx", report_workbook(), [{"op": "delete_sheet", "sheet": "Data"}])
    await _edit(pool, "xlsx", report_workbook(), [{"op": "delete_sheet", "sheet": "Notes"}])


async def test_table_column_formulas_follow_a_rename(pool: DocumentWorkerPool) -> None:
    from openpyxl import load_workbook
    from openpyxl.worksheet.table import Table, TableFormula

    def build(workbook: Any) -> None:
        sheet = workbook.active
        sheet.title = "Data"
        sheet.append(["Amount", "Scaled"])
        sheet.append([5, "=Rates!$A$1*2"])
        table = Table(displayName="Scaled", ref="A1:B2")
        table._initialise_columns()
        table.tableColumns[1].calculatedColumnFormula = TableFormula(attr_text="Rates!$A$1*2")
        sheet.add_table(table)
        workbook.create_sheet("Rates")["A1"] = 3

    _, output = await _edit(
        pool,
        "xlsx",
        _workbook(build),
        [{"op": "rename_sheet", "sheet": "Rates", "name": "Prices"}],
    )

    table = load_workbook(io.BytesIO(output))["Data"].tables["Scaled"]
    assert table.tableColumns[1].calculatedColumnFormula.attr_text == "Prices!$A$1*2"


async def test_rows_inserted_above_a_total_move_its_formula_name_table_and_charts(
    pool: DocumentWorkerPool,
) -> None:
    from openpyxl import load_workbook

    result, output = await _edit(
        pool, "xlsx", report_workbook(), [{"op": "insert_rows", "sheet": "Data", "at": 3}]
    )

    sheet = load_workbook(io.BytesIO(output))["Data"]
    assert sheet["B5"].value == "=SUM(B2:B4)"
    assert sheet.tables["Months"].ref == "A1:B4"
    assert sheet.defined_names["Total"].attr_text == "Data!$B$5"
    # Both charts read Data, and the saved drawings passed the preservation check.
    for chart in _xml_parts(output, "xl/charts/chart"):
        assert [f.text for f in chart.iter(f"{_C}f")] == [
            "'Data'!B1",
            "'Data'!$A$2:$A$4",
            "'Data'!$B$2:$B$4",
        ]
    [drawing, _] = _xml_parts(output, "xl/drawings/drawing")
    picture = drawing.find(f"{_XDR}oneCellAnchor/{_XDR}pic/../{_XDR}from")
    assert picture.findtext(f"{_XDR}row") == "6"
    assert result["changes"][0]["formulas"][0]["where"] == "Data!B5"


async def test_inserted_column_inside_a_picture_moves_it_without_stretching(
    pool: DocumentWorkerPool,
) -> None:
    _, output = await _edit(
        pool, "xlsx", excel_style_workbook(), [{"op": "insert_columns", "sheet": "Data", "at": "B"}]
    )

    [drawing] = _xml_parts(output, "xl/drawings/drawing")
    columns = {
        anchor.find(f"{_XDR}pic") is not None: (
            anchor.findtext(f"{_XDR}from/{_XDR}col"),
            anchor.findtext(f"{_XDR}to/{_XDR}col"),
        )
        for anchor in drawing.iter(f"{_XDR}twoCellAnchor")
    }
    # The picture is set to move but not size with cells; the chart moves with them.
    assert columns == {True: ("0", "1"), False: ("4", "11")}


async def test_positions_on_the_sheet_follow_inserted_rows(pool: DocumentWorkerPool) -> None:
    from openpyxl import load_workbook
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    def build(workbook: Any) -> None:
        sheet = workbook.active
        sheet.title = "Data"
        sheet.append(["Amount", "Target"])
        sheet.append([5, 4])
        sheet.merge_cells("C2:D3")
        sheet["A4"].hyperlink = "https://example.com/"
        sheet.row_dimensions[4].height = 30
        rule = FormulaRule(formula=["A2>B2"], fill=PatternFill("solid", start_color="FF0000"))
        sheet.conditional_formatting.add("A2:A3", rule)
        dropdown = DataValidation(type="list", formula1="$B$2:$B$3")
        dropdown.add("E2:E3")
        sheet.add_data_validation(dropdown)
        sheet.freeze_panes = "A2"
        sheet.print_area = "A1:E4"

    _, output = await _edit(
        pool, "xlsx", _workbook(build), [{"op": "insert_rows", "sheet": "Data", "at": 2}]
    )

    sheet = load_workbook(io.BytesIO(output))["Data"]
    assert {str(merged) for merged in sheet.merged_cells.ranges} == {"C3:D4"}
    assert sheet["A5"].hyperlink.ref == "A5"
    assert sheet.row_dimensions[5].height == 30
    [formatting] = sheet.conditional_formatting
    assert (str(formatting.sqref), formatting.rules[0].formula) == ("A3:A4", ["A3>B3"])
    [dropdown] = sheet.data_validations.dataValidation
    assert (str(dropdown.sqref), dropdown.formula1) == ("E3:E4", "$B$3:$B$4")
    # The header stays the only frozen row.
    assert sheet.freeze_panes == "A2"
    assert sheet.print_area == "'Data'!$A$1:$E$5"


async def test_deleted_table_column_leaves_ref_errors_with_a_warning(
    pool: DocumentWorkerPool,
) -> None:
    from openpyxl import load_workbook
    from openpyxl.worksheet.table import Table

    def build(workbook: Any) -> None:
        sheet = workbook.active
        sheet.title = "Data"
        for row in (["Region", "Amount", "Tax"], ["North", 5, "=[@Amount]*0.2"]):
            sheet.append(row)
        sheet.add_table(Table(displayName="Sales", ref="A1:C2"))
        sheet["E1"] = "=SUM(Sales[Tax])"

    result, output = await _edit(
        pool, "xlsx", _workbook(build), [{"op": "delete_columns", "sheet": "Data", "at": "B"}]
    )

    sheet = load_workbook(io.BytesIO(output))["Data"]
    assert (sheet["B2"].value, sheet["D1"].value) == ("=#REF!*0.2", "=SUM(Sales[Tax])")
    table = sheet.tables["Sales"]
    assert (table.ref, [column.name for column in table.tableColumns]) == (
        "A1:B2",
        ["Region", "Tax"],
    )
    assert "Data!B2 used deleted cells: '[@Amount]' now reads #REF!." in result["warnings"]


async def test_pivot_sources_refuse_row_moves_renames_and_deletes(
    pool: DocumentWorkerPool,
) -> None:
    from openpyxl.pivot.cache import (
        CacheDefinition,
        CacheField,
        CacheSource,
        SharedItems,
        WorksheetSource,
    )
    from openpyxl.pivot.table import Location, PivotField, TableDefinition

    def build(workbook: Any) -> None:
        workbook.active.title = "Data"
        for row in (["Month", "Sales"], ["Jan", 1], ["Feb", 2]):
            workbook.active.append(row)
        pivot = TableDefinition(
            name="Monthly",
            cacheId=1,
            dataCaption="Values",
            location=Location(ref="A1:B3", firstHeaderRow=1, firstDataRow=1, firstDataCol=1),
            pivotFields=[PivotField(), PivotField(dataField=True)],
        )
        pivot.cache = CacheDefinition(
            cacheSource=CacheSource(
                type="worksheet", worksheetSource=WorksheetSource(ref="A1:B3", sheet="Data")
            ),
            cacheFields=[
                CacheField(name=field, sharedItems=SharedItems()) for field in ("Month", "Sales")
            ],
        )
        workbook.create_sheet("Summary")._pivots.append(pivot)

    data = _workbook(build)
    for operation, refusal in (
        ({"op": "delete_rows", "sheet": "Data", "at": 3}, "rows can't be deleted"),
        ({"op": "rename_sheet", "sheet": "Data", "name": "Q1"}, "the sheet can't be renamed"),
        ({"op": "delete_sheet", "sheet": "Data"}, "the sheet can't be deleted"),
    ):
        with pytest.raises(DocumentRequestError, match=rf"'Monthly' .*{refusal}"):
            await _edit(pool, "xlsx", data, [operation])


async def test_workbook_readback_reports_cleared_cells(pool: DocumentWorkerPool) -> None:
    result, _ = await _edit(
        pool,
        "xlsx",
        sales_workbook(),
        [{"op": "set_cells", "sheet": "Sales", "anchor": "A2", "values": [[None]]}],
    )

    assert result["readback"]["blocks"][0]["cells"] == [{"ref": "A2", "value": None}]


async def test_word_edit_of_an_inherited_header_keeps_its_field(pool: DocumentWorkerPool) -> None:
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    document = Document()
    document.add_paragraph("First section")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    document.sections[0].header.paragraphs[0]._p.append(field)
    document.add_section(WD_SECTION.NEW_PAGE)
    document.add_paragraph("Second section")

    _, output = await _edit(
        pool,
        "docx",
        _saved(document),
        [{"op": "set_header", "section": 2, "text": "Appendix"}],
    )

    sections = Document(io.BytesIO(output)).sections
    fields = [
        len(section.header._element.findall(f".//{qn('w:fldSimple')}")) for section in sections
    ]
    assert fields == [1, 1]
    assert "Appendix" in sections[1].header._element.xpath("string(.)")
    assert "Appendix" not in sections[0].header._element.xpath("string(.)")


async def test_cleared_word_template_keeps_its_sections(pool: DocumentWorkerPool) -> None:
    from docx import Document
    from docx.enum.section import WD_ORIENT, WD_SECTION

    document = Document()
    document.add_paragraph("Cover")
    document.add_section(WD_SECTION.NEW_PAGE).orientation = WD_ORIENT.LANDSCAPE
    document.add_paragraph("Body")
    pool_args = [{"op": "insert_paragraphs", "paragraphs": ["New body"]}]

    result = await pool.run(
        "edit",
        document_format="docx",
        data=_saved(document),
        args={
            "operations": pool_args,
            "clear": True,
            "max_chars": 60_000,
            "source_ref": "template:default.docx",
            "author": "Report Agent",
            "max_cells": 1_500_000,
        },
    )

    assert result.data is not None
    created = Document(io.BytesIO(result.data))
    assert [section.orientation for section in created.sections] == [
        WD_ORIENT.PORTRAIT,
        WD_ORIENT.LANDSCAPE,
    ]
    assert [paragraph.text for paragraph in created.paragraphs] == ["", "New body"]


async def test_word_write_through_a_merged_cell_is_refused(pool: DocumentWorkerPool) -> None:
    from docx import Document

    document = Document()
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1))
    data = _saved(document)

    with pytest.raises(DocumentRequestError, match="which a merged cell covers"):
        await _edit(
            pool,
            "docx",
            data,
            [{"op": "set_table_cells", "table_index": 0, "values": [["first", "second"]]}],
        )

    _, output = await _edit(
        pool,
        "docx",
        data,
        [{"op": "set_table_cells", "table_index": 0, "values": [["merged", ""], ["a", "b"]]}],
    )
    rows = Document(io.BytesIO(output)).tables[0].rows
    assert [cell.text for cell in rows[0].cells] == ["merged", "merged"]
    assert [cell.text for cell in rows[1].cells] == ["a", "b"]


async def test_word_table_rows_copy_formatting_without_merges_or_bookmarks(
    pool: DocumentWorkerPool,
) -> None:
    from docx import Document
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls, qn
    from docx.shared import Pt

    document = Document()
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(1, 0))
    table.rows[1].height = Pt(30)
    table.cell(1, 1).paragraphs[0]._p.append(
        parse_xml(f'<w:bookmarkStart {nsdecls("w")} w:id="1" w:name="Target"/>')
    )
    operation = {"op": "set_table_cells", "table_index": 0, "start_row": 2, "values": [["", "new"]]}

    _, output = await _edit(pool, "docx", _saved(document), [operation])

    saved = Document(io.BytesIO(output)).tables[0]
    assert saved.cell(2, 0)._tc is not saved.cell(1, 0)._tc
    assert [cell.text for cell in saved.rows[2].cells] == ["", "new"]
    assert saved.rows[2].height == Pt(30)
    assert len(saved._tbl.findall(f".//{qn('w:bookmarkStart')}")) == 1


async def test_word_text_rewrites_keep_bookmarks_around_their_text(
    pool: DocumentWorkerPool,
) -> None:
    from docx import Document
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    def bookmarked(*parts: str) -> bytes:
        document = Document()
        paragraph = document.add_paragraph()
        for part in parts:
            if part in ("[", "]"):
                tag = "bookmarkStart" if part == "[" else "bookmarkEnd"
                name = ' w:name="Target"' if part == "[" else ""
                paragraph._p.append(parse_xml(f'<w:{tag} {nsdecls("w")} w:id="1"{name}/>'))
            else:
                paragraph.add_run(part)
        return _saved(document)

    def rewrite(expect_text: str) -> list[dict[str, Any]]:
        return [{"op": "set_paragraph", "index": 0, "expect_text": expect_text, "runs": ["New"]}]

    _, output = await _edit(pool, "docx", bookmarked("[", "Old", "]"), rewrite("Old"))
    children = Document(io.BytesIO(output)).paragraphs[0]._p
    assert [child.tag.rsplit("}", 1)[1] for child in children] == [
        "bookmarkStart",
        "r",
        "bookmarkEnd",
    ]
    with pytest.raises(DocumentRequestError, match="bookmark covers part of this text"):
        await _edit(pool, "docx", bookmarked("Keep ", "[", "this", "]"), rewrite("Keep"))


async def test_deleting_paragraphs_keeps_comment_and_bookmark_ranges_whole(
    pool: DocumentWorkerPool,
) -> None:
    from docx import Document
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    document = Document()
    first, second = document.add_paragraph("First"), document.add_paragraph("Second")
    document.add_comment((first.runs[0], second.runs[0]), text="Spans both")
    document.add_paragraph("Third")._p.append(
        parse_xml(f'<w:bookmarkStart {nsdecls("w")} w:id="7" w:name="Target"/>')
    )
    document.add_paragraph("Fourth")._p.append(
        parse_xml(f'<w:bookmarkEnd {nsdecls("w")} w:id="7"/>')
    )
    data = _saved(document)

    def delete(index: int, count: int, expect_text: str) -> list[dict[str, Any]]:
        return [
            {"op": "delete_paragraphs", "index": index, "count": count, "expect_text": expect_text}
        ]

    for index, expect_text, kind in ((0, "First", "comment"), (2, "Third", "bookmark")):
        with pytest.raises(DocumentRequestError, match=f"A {kind} covers text inside and outside"):
            await _edit(pool, "docx", data, delete(index, 1, expect_text))

    _, output = await _edit(pool, "docx", data, delete(0, 2, "First"))
    assert list(Document(io.BytesIO(output)).comments) == []


async def test_word_image_fits_the_section_it_is_inserted_in(pool: DocumentWorkerPool) -> None:
    from docx import Document
    from docx.shared import Pt

    document = Document()
    document.add_paragraph("Narrow")
    document.sections[0].page_width = Pt(360)
    document.add_section().page_width = Pt(1000)
    document.add_paragraph("Wide")
    operation = {
        "op": "add_image",
        "image_file_id": {"entity_id": str(uuid4()), "label": "logo.png"},
        "width": 500,
        "index": 0,
        "expect_text": "Narrow",
        "position": "after",
    }

    _, output = await _edit(pool, "docx", _saved(document), [operation], images=[PNG_PIXEL])

    [picture] = Document(io.BytesIO(output)).inline_shapes
    room = Pt(360) - document.sections[0].left_margin - document.sections[0].right_margin
    assert (picture.width, picture.height) == (room, room)


async def test_word_readback_covers_paragraphs_headers_comments_and_controls(
    pool: DocumentWorkerPool,
) -> None:
    from docx import Document
    from docx.oxml import OxmlElement

    document = Document(io.BytesIO(memo_document()))
    control = OxmlElement("w:sdt")
    content = OxmlElement("w:sdtContent")
    content.append(Document().add_paragraph("Client name")._p)
    control.append(content)
    document.element.body.sectPr.addprevious(control)

    result, _ = await _edit(
        pool,
        "docx",
        _saved(document),
        [
            {"op": "set_paragraph", "index": 0, "expect_text": "Title", "runs": ["Renamed"]},
            {"op": "set_header", "text": "New header"},
            {"op": "add_comment", "index": 1, "expect_text": "Plain", "text": "Agent note"},
            {"op": "replace_text", "find": "Client name", "replace": "Acme"},
        ],
    )

    readback = result["readback"]
    texts = [block["text"]["content"] for block in readback["blocks"]]
    assert texts == ["Renamed", "Plain bold", "Acme"]
    assert readback["headers"][0]["text"]["content"] == "New header"
    assert readback["comments"][0]["text"]["content"] == "Agent note"


async def test_word_replacement_keeps_a_nonbreaking_hyphen(pool: DocumentWorkerPool) -> None:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    document = Document()
    run = document.add_paragraph().add_run("A")
    run._r.append(OxmlElement("w:noBreakHyphen"))
    text = OxmlElement("w:t")
    text.text = "B"
    run._r.append(text)
    document.add_paragraph("A later")

    _, output = await _edit(
        pool, "docx", _saved(document), [{"op": "replace_text", "find": "A", "replace": "C"}]
    )

    paragraphs = Document(io.BytesIO(output)).paragraphs
    assert paragraphs[0]._p.findall(f".//{qn('w:noBreakHyphen')}")
    assert paragraphs[1].text == "C later"


async def test_resizing_a_deck_table_through_a_vertical_merge_is_refused(
    pool: DocumentWorkerPool,
) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    frame = slide.shapes.add_table(2, 1, Inches(1), Inches(1), Inches(3), Inches(1))
    frame.table.cell(0, 0).merge(frame.table.cell(1, 0))
    operation = {
        "op": "set_table",
        "slide_id": slide.slide_id,
        "shape_id": frame.shape_id,
        "rows": [["Only"]],
    }

    with pytest.raises(DocumentRequestError, match="cut through a merged cell"):
        await _edit(pool, "pptx", _saved(presentation), [operation])


async def test_duplicate_slide_keeps_its_transition_and_notes_formatting(
    pool: DocumentWorkerPool,
) -> None:
    from pptx import Presentation
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide._element.append(parse_xml(f"<p:transition {nsdecls('p')}><p:fade/></p:transition>"))
    notes = slide.notes_slide.notes_text_frame
    notes.text = "Say "
    emphasis = notes.paragraphs[0].add_run()
    emphasis.text = "this"
    emphasis.font.bold = True

    result, output = await _edit(
        pool, "pptx", _saved(presentation), [{"op": "duplicate_slide", "slide_id": slide.slide_id}]
    )

    copy = Presentation(io.BytesIO(output)).slides.get(result["changes"][0]["slide_id"])
    assert copy._element.xpath("./p:transition/p:fade")
    runs = copy.notes_slide.notes_text_frame.paragraphs[0].runs
    assert [(run.text, run.font.bold) for run in runs] == [("Say ", None), ("this", True)]


async def test_deleted_slide_leaves_the_deck_sections(pool: DocumentWorkerPool) -> None:
    from lxml import etree
    from pptx import Presentation

    sections = "http://schemas.microsoft.com/office/powerpoint/2010/main"
    presentation = Presentation()
    kept, deleted = (
        presentation.slides.add_slide(presentation.slide_layouts[6]).slide_id for _ in range(2)
    )
    presentation._element.append(
        etree.fromstring(
            '<p:extLst xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:ext uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}">'
            f'<p14:sectionLst xmlns:p14="{sections}"><p14:section name="All" '
            'id="{2B1D4E1A-8C2E-4E57-9F0B-6C1C1E1D2A3B}"><p14:sldIdLst>'
            f'<p14:sldId id="{kept}"/><p14:sldId id="{deleted}"/>'
            "</p14:sldIdLst></p14:section></p14:sectionLst></p:ext></p:extLst>"
        )
    )

    _, output = await _edit(
        pool, "pptx", _saved(presentation), [{"op": "delete_slide", "slide_id": deleted}]
    )

    saved = Presentation(io.BytesIO(output))._element
    listed = [entry.get("id") for entry in saved.iter(f"{{{sections}}}sldId")]
    assert listed == [str(kept)]


async def test_deck_edit_read_back_leaves_inherited_text_colour_alone(
    pool: DocumentWorkerPool,
) -> None:
    from pptx import Presentation

    presentation = Presentation()
    layout = presentation.slide_layouts[5].name

    _, output = await _edit(
        pool,
        "pptx",
        _saved(presentation),
        [{"op": "add_slide", "layout": layout, "placeholders": [{"idx": 0, "paragraphs": ["Q3"]}]}],
    )

    title = Presentation(io.BytesIO(output)).slides[0].shapes.title
    [run] = title.text_frame.paragraphs[0].runs
    # An empty solid fill renders black, hiding text on a dark layout.
    assert run.font.fill.type is None


async def test_new_deck_table_takes_the_decks_default_table_style(
    pool: DocumentWorkerPool,
) -> None:
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE

    style_id = "{6F3C2E8A-5B1D-4C8E-9A7F-3D2B1E0C4A51}"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    styles = presentation.part.part_related_by(RELATIONSHIP_TYPE.TABLE_STYLES)
    styles._blob = (
        '<a:tblStyleLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        f'def="{style_id}"/>'
    ).encode()

    result, output = await _edit(
        pool,
        "pptx",
        _saved(presentation),
        [
            {
                "op": "add_table",
                "slide_id": slide.slide_id,
                "rows": [["Region"], ["EMEA"]],
                "left": 10,
                "top": 10,
                "width": 200,
                "height": 60,
            }
        ],
    )

    saved = Presentation(io.BytesIO(output)).slides[0]
    [table] = [
        shape for shape in saved.shapes if shape.shape_id == result["changes"][0]["shape_id"]
    ]
    assert table._element.xpath(".//a:tableStyleId/text()") == [style_id]


async def test_large_edit_result_stays_within_the_page_budget(pool: DocumentWorkerPool) -> None:
    from pptx import Presentation

    presentation = Presentation()
    layout = presentation.slide_layouts[6]
    layout.name = "L" * 100
    operations = [{"op": "add_slide", "layout": layout.name}] * 500

    result, _ = await _edit(pool, "pptx", _saved(presentation), operations)

    # The rest of the page holds the saved File's fields.
    assert len(json.dumps(result, separators=(",", ":"))) <= 60_000 - 1_000
    assert len(result["changes"]) + result["changes_omitted"] == 500
    assert result["readback"]["slides_truncated"] is True


def test_warnings_past_the_cap_are_counted_as_omitted() -> None:
    from services.documents.editing import EditLog

    log = EditLog({"max_chars": 60_000, "source_ref": "file:source/revision:base"})
    for number in range(51):
        log.warn(f"Warning {number}.")

    result = log.result(dict)

    assert (len(result["warnings"]), result["warnings_omitted"]) == (50, 1)


def test_a_failed_allocation_during_an_edit_reaches_the_worker_loop() -> None:
    from services.documents.editing import EditLog, run_operations

    def allocate(_operation: dict[str, Any], _log: EditLog) -> None:
        raise MemoryError

    log = EditLog({"max_chars": 60_000, "source_ref": "file:source/revision:base"})
    # The worker exits on MemoryError, so the edit loop mustn't turn it into a request error.
    with pytest.raises(MemoryError):
        run_operations([{"op": "allocate"}], {"allocate": allocate}, log)


async def test_deck_runs_and_table_addresses_become_links(pool: DocumentWorkerPool) -> None:
    from pptx import Presentation

    created, data = await _edit(
        pool, "pptx", _DEFAULT_DECK.read_bytes(), [{"op": "add_slide", "layout": "Title Only"}]
    )
    slide_id = created["changes"][0]["slide_id"]
    reference = "https://www.tiktok.com/@venue/video/7573512548981411094"

    _, output = await _edit(
        pool,
        "pptx",
        data,
        [
            {
                "op": "add_text_box",
                "slide_id": slide_id,
                "left": 37,
                "top": 104,
                "width": 300,
                "height": 40,
                "paragraphs": [{"runs": ["Reference: ", {"text": "HERE", "link": reference}]}],
            },
            {
                "op": "add_table",
                "slide_id": slide_id,
                "rows": [["Idea", "Reference"], ["Snooze", f"Pace: {reference}."]],
                "left": 37,
                "top": 160,
                "width": 645,
                "height": 44,
            },
        ],
    )

    shapes = Presentation(io.BytesIO(output)).slides.get(slide_id).shapes
    [box] = [shape for shape in shapes if shape.has_text_frame and shape.text_frame.text]
    plain, linked = box.text_frame.paragraphs[0].runs
    assert plain.hyperlink.address is None
    assert (linked.text, linked.hyperlink.address) == ("HERE", reference)
    [table] = [shape.table for shape in shapes if shape.has_table]
    runs = table.cell(1, 1).text_frame.paragraphs[0].runs
    assert [(run.text, run.hyperlink.address) for run in runs] == [
        ("Pace: ", None),
        (reference, reference),
        (".", None),
    ]


async def test_word_runs_and_table_addresses_become_links(pool: DocumentWorkerPool) -> None:
    from docx import Document

    reference = "https://www.instagram.com/reel/DaXe78chSU5/"
    _, output = await _edit(
        pool,
        "docx",
        memo_document(),
        [
            {
                "op": "insert_paragraphs",
                "index": 1,
                "expect_text": "Plain",
                "paragraphs": [{"runs": ["See ", {"text": "the reel", "link": reference}]}],
            },
            {"op": "insert_table", "rows": [["Idea", "Reference"], ["Snooze", reference]]},
            {"op": "set_table_cells", "table_index": 0, "values": [[f"Was {reference}"]]},
        ],
    )

    document = Document(io.BytesIO(output))
    [paragraph] = [item for item in document.paragraphs if item.text == "See the reel"]
    [link] = paragraph.hyperlinks
    assert (link.text, link.address) == ("the reel", reference)
    assert link.runs[0].font.underline is True
    cells = [
        table.cell(row, column).paragraphs[0]
        for table, row, column in ((document.tables[1], 1, 1), (document.tables[0], 0, 0))
    ]
    assert [[item.address for item in cell.hyperlinks] for cell in cells] == [
        [reference],
        [reference],
    ]
    assert [cell.text for cell in cells] == [reference, f"Was {reference}"]


@pytest.mark.parametrize(
    "link",
    ["javascript:alert(1)", "file:///etc/passwd", "www.example.com", "https://", "mailto:nobody"],
)
def test_links_other_than_web_and_email_addresses_are_refused(link: str) -> None:
    from pydantic import ValidationError

    operation = {
        "op": "insert_paragraphs",
        "paragraphs": [{"runs": [{"text": "Click", "link": link}]}],
    }
    with pytest.raises(ValidationError, match="http, https, or mailto"):
        _ADAPTERS["docx"].validate_python([operation])


def test_cell_addresses_end_before_sentence_punctuation() -> None:
    from services.documents.editing import linked_runs

    assert linked_runs("See (https://a.example/b), then javascript://c") == [
        {"text": "See ("},
        {"text": "https://a.example/b", "link": "https://a.example/b"},
        {"text": "), then javascript://c"},
    ]
