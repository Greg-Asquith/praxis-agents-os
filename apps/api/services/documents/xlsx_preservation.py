# apps/api/services/documents/xlsx_preservation.py

"""Charts and pictures that workbook edits keep, and the check that they were kept.

Runs only inside the document worker. openpyxl reads native charts and pictures
and writes them back, but drops shapes, other drawing objects, and some chart
settings. Edits refuse drawings outside the qualified set before loading, put
back the chart settings openpyxl reads but doesn't carry, and compare every
chart and picture before and after the save, so a loss fails the edit instead
of reaching a revision. The qualified set and the losses the comparison allows
are recorded in docs/implementation/document-tools.md; an openpyxl upgrade
needs that record checked again.
"""

import hashlib
import posixpath
import re
import zipfile
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import suppress
from copy import deepcopy
from functools import partial
from typing import Any, NamedTuple

from services.documents.reading import DocumentRequestError, local_name, name

_PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
_RELATIONSHIPS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_SPREADSHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{" + _RELATIONSHIPS + "}"
_OFFICE_DOCUMENT = _RELATIONSHIPS + "/officeDocument"
_WORKSHEET = _RELATIONSHIPS + "/worksheet"
_DRAWING = _RELATIONSHIPS + "/drawing"
_CHART = _RELATIONSHIPS + "/chart"
_IMAGE = _RELATIONSHIPS + "/image"
_CHART_URI = "http://schemas.openxmlformats.org/drawingml/2006/chart"
# Excel's chart style gallery parts. The chart's look is in the chart part itself.
_CHART_STYLE_RELS = {
    "http://schemas.microsoft.com/office/2011/relationships/chartStyle",
    "http://schemas.microsoft.com/office/2011/relationships/chartColorStyle",
}
_MAX_PART_BYTES = 4 * 1024 * 1024
_CHUNK_BYTES = 64 * 1024
DRAWING_PARTS = re.compile(
    r"^xl/(?:drawings/(?:_rels/)?[^/]+\.xml(?:\.rels)?|charts/(?:_rels/)?[^/]+\.(?:xml|rels)"
    r"|media/[^/]+)$"
)
_QUALIFIED_PLOTS = {"barChart", "lineChart", "pieChart", "areaChart"}
_QUALIFIED_IMAGES = {".png", ".jpeg", ".jpg"}
_ANCHORS = {f"{_XDR}absoluteAnchor", f"{_XDR}oneCellAnchor", f"{_XDR}twoCellAnchor"}
_ANCHOR_PLACEMENT = {f"{_XDR}from", f"{_XDR}to", f"{_XDR}pos", f"{_XDR}ext", f"{_XDR}clientData"}
_DRAWING_FEATURES = {
    "sp": "shapes",
    "cxnSp": "shapes",
    "grpSp": "grouped drawings",
    "contentPart": "ink drawings",
}
# Extensions that carry only ids Excel uses while co-authoring, and the #N/A plotting option.
_TRANSIENT_EXTENSIONS = {
    "{C3380CC4-5D6E-409C-BE32-E72D297353CC}",
    "{FF2B5EF4-FFF2-40B4-BE49-F238E27FC236}",
    "{56B9EC1D-385E-4148-901F-78D8002777C0}",
}
# Parts openpyxl rebuilds without these: cached values, the chart's language and
# print margins, and the frame position, which the anchor decides in a workbook.
_TRANSIENT_ELEMENTS = {
    f"{_C}strCache",
    f"{_C}numCache",
    f"{_C}multiLvlStrCache",
    f"{_C}lang",
    f"{_C}printSettings",
    f"{_XDR}xfrm",
}
_FALSE_BY_DEFAULT = {f"{_C}autoTitleDeleted", f"{_C}date1904"}
_DEFAULT_CHART_NAME = re.compile(r"^Chart \d+$")
_TEXT_PROPERTIES = {f"{_C}txPr", f"{_C}rich"}


class _Relationship(NamedTuple):
    kind: str
    target: str | None


class _Drawing(NamedTuple):
    sheet: str
    part: str


# A chart or picture's label for messages, and its form for comparison.
type Fact = tuple[str, Any]
# (column, column offset, row, row offset) of a drawing anchor's corner, 0-based.
type Marker = tuple[int, int, int, int]
# A drawing anchor's top-left corner and, for a two-cell anchor, its bottom-right one.
type Corners = tuple[Marker, Marker | None]
_MARKER_FIELDS = ("col", "colOff", "row", "rowOff")


def unsupported_features(archive: zipfile.ZipFile) -> set[str]:
    """Returns the drawing features a person would recognise that edits can't keep."""
    features: set[str] = set()
    pictures: set[str] = set()
    for drawing in _drawings(archive):
        relationships = part_relationships(archive, drawing.part)
        if any(
            relationship.target is None or relationship.kind not in {_CHART, _IMAGE}
            for relationship in relationships.values()
        ):
            features.add("links on pictures or charts")
        for content in _anchor_contents(_xml(archive, drawing.part)):
            feature, target = _content_kind(content, relationships)
            if feature == "chart" and target:
                features |= _chart_features(archive, target)
            elif feature == "picture" and target:
                pictures.add(target)
                if posixpath.splitext(target)[1].lower() not in _QUALIFIED_IMAGES:
                    features.add("pictures other than PNG and JPEG")
            elif feature not in {"chart", "picture"}:
                features.add(feature)
    for part in archive.namelist():
        if part.lower().startswith("xl/media/") and part not in pictures:
            features.add("images outside drawings, such as sheet backgrounds")
    return features


def has_drawings(archive: zipfile.ZipFile) -> bool:
    return next(_drawings(archive), None) is not None


def keep_chart_settings(workbook: Any, archive: zipfile.ZipFile) -> None:
    """Puts back chart settings openpyxl reads but doesn't carry to the save.

    openpyxl reads each drawing's charts in anchor-type order, so the source
    parts are listed the same way to pair them with the loaded charts.
    """
    sources: dict[str, list[str]] = {}
    for drawing in _drawings(archive):
        sources.setdefault(drawing.sheet, []).extend(_chart_parts(archive, drawing.part))
    for sheet in workbook.worksheets:
        parts = sources.get(sheet.title, [])
        if len(parts) != len(sheet._charts):
            raise DocumentRequestError(
                f"A chart on {name(sheet.title)} can't be read, so editing would remove it."
            )
        for chart, part in zip(sheet._charts, parts, strict=True):
            _keep_settings(chart, _xml(archive, part))
            _drop_empty_runs([chart, chart.title, chart.legend, *chart._axes.values()], set())
        for image in sheet._images:
            _drop_empty_picture_defaults(image)


def drawing_facts(
    archive: zipfile.ZipFile,
    rewrite: Callable[[str, str], str] | None = None,
    place: Callable[[str, str | None, Corners], Corners] | None = None,
) -> dict[str, Counter[Fact]]:
    """Returns each sheet's charts and pictures in a form that ignores allowed losses.

    `rewrite` maps a chart formula on a sheet, and `place` an anchor's corners
    on a sheet given its `editAs`, so an edit's renames and moves can be applied
    to the facts. Both take the sheet's title in this archive.
    """
    facts: dict[str, Counter[Fact]] = {}
    for drawing in _drawings(archive):
        relationships = part_relationships(archive, drawing.part)
        sheet_rewrite = (
            (lambda text, sheet=drawing.sheet: rewrite(text, sheet)) if rewrite else None
        )
        context = _Context(archive, relationships, sheet_rewrite or (lambda text: text))
        for anchor in _xml(archive, drawing.part):
            if anchor.tag not in _ANCHORS:
                continue
            placed = anchor
            if place is not None:
                placed = _placed(anchor, partial(place, drawing.sheet))
            node = _canonical(placed, context)
            label = f"the {_object_kind(anchor)} at {name(drawing.sheet)}!{_anchor_cell(anchor)}"
            facts.setdefault(drawing.sheet, Counter())[(label, node)] += 1
    return facts


def check_preserved(
    before: dict[str, Counter[Fact]], after: dict[str, Counter[Fact]], sheets: dict[str, str | None]
) -> None:
    """Fails when a chart or picture of a kept sheet is missing or changed after the save.

    `sheets` maps each original sheet title to its title after the edit, or None
    when the edit deleted it, so a deleted sheet's own drawings may go with it.
    """
    for title, objects in before.items():
        final = sheets.get(title)
        if final is None:
            continue
        saved = Counter(node for _, node in after.get(final, Counter()).elements())
        for (label, node), count in objects.items():
            if saved[node] < count:
                raise DocumentRequestError(
                    f"Saving would change or remove {label}. Nothing was saved."
                )
            saved[node] -= count


def _placed(anchor: Any, place: Callable[[str | None, Corners], Corners]) -> Any:
    """Returns a copy of an anchor with its corners moved by `place`."""
    placed = deepcopy(anchor)
    start, end = (_marker_fields(placed.find(f"{_XDR}{tag}")) for tag in ("from", "to"))
    if start is None:
        return placed
    corners = (_marker(start), _marker(end) if end is not None else None)
    for fields, moved in zip((start, end), place(anchor.get("editAs"), corners), strict=True):
        if fields is not None and moved is not None:
            for field, value in zip(fields, moved, strict=True):
                field.text = str(value)
    return placed


def _marker_fields(corner: Any) -> list[Any] | None:
    if corner is None:
        return None
    fields = [corner.find(f"{_XDR}{field}") for field in _MARKER_FIELDS]
    return None if any(field is None for field in fields) else fields


def _marker(fields: list[Any]) -> Marker:
    column, column_offset, row, row_offset = (int((field.text or "0").strip()) for field in fields)
    return column, column_offset, row, row_offset


class _Context:
    def __init__(
        self,
        archive: zipfile.ZipFile,
        relationships: dict[str, _Relationship],
        rewrite: Callable[[str], str],
    ) -> None:
        self.archive = archive
        self.relationships = relationships
        self.rewrite = rewrite

    def resolve(self, rel_id: str) -> Any:
        relationship = self.relationships.get(rel_id)
        if relationship is None or relationship.target is None:
            return ("missing", rel_id)
        if relationship.kind == _IMAGE:
            # openpyxl renames image parts, so only the bytes identify a picture.
            return ("image", _digest(self.archive, relationship.target))
        if relationship.kind == _CHART:
            chart = _Context(
                self.archive, part_relationships(self.archive, relationship.target), self.rewrite
            )
            return _canonical(_xml(self.archive, relationship.target), chart)
        return ("other", relationship.kind)


def _canonical(element: Any, context: _Context) -> Any:
    """Returns a hashable form of an element without the losses openpyxl's save may cause."""
    tag = element.tag
    if tag in _TRANSIENT_ELEMENTS or _is_transient(element):
        return None
    attributes = tuple(
        sorted(
            (key, _attribute(key, value, context))
            for key, value in element.attrib.items()
            if _kept_attribute(element, key, value)
        )
    )
    children = [
        node for child in _children(element) if (node := _canonical(child, context)) is not None
    ]
    if local_name(tag).endswith("Chart") and tag.startswith(_C):
        children = _ordered_series(children)
    text = (element.text or "").strip()
    if tag == f"{_C}f":
        text = context.rewrite(f"={text}")[1:]
    node = (tag, attributes, text, tuple(children))
    return None if _carries_nothing(node) else node


def _is_transient(element: Any) -> bool:
    tag = element.tag
    if tag in {f"{_C}extLst", f"{_A}extLst"}:
        return all(extension.get("uri") in _TRANSIENT_EXTENSIONS for extension in element)
    if tag in _FALSE_BY_DEFAULT:
        return element.get("val") in {"0", "false"}
    return tag == f"{_A}prstDash" and element.get("val") == "solid"


def _kept_attribute(element: Any, key: str, value: str) -> bool:
    if value == "" or key in {"lang", "altLang"}:
        return False
    if element.tag == f"{_XDR}cNvPr":
        return key != "id" and not (key == "name" and _DEFAULT_CHART_NAME.match(value))
    return not (key == "u" and value == "none")


def _attribute(key: str, value: str, context: _Context) -> Any:
    if key.startswith(_R):
        return context.resolve(value)
    return {"true": "1", "false": "0"}.get(value, value)


def _children(element: Any) -> Iterator[Any]:
    """Yields child elements, with alternate content replaced by its fallback, as openpyxl reads it."""
    for child in element:
        if child.tag != f"{_MC}AlternateContent":
            yield child
            continue
        for branch in child:
            if branch.tag == f"{_MC}Fallback":
                yield from branch


def _ordered_series(children: list[Any]) -> list[Any]:
    """Sorts series by their order and renumbers it from 0, as openpyxl's save does."""
    series = [child for child in children if child[0] == f"{_C}ser"]
    if not series:
        return children
    series.sort(key=lambda node: int(_child_value(node, f"{_C}order") or 0))
    renumbered = iter(tuple(_with_order(node, position) for position, node in enumerate(series)))
    return [next(renumbered) if child[0] == f"{_C}ser" else child for child in children]


def _with_order(node: Any, position: int) -> Any:
    tag, attributes, text, children = node
    children = tuple(
        (child[0], (("val", str(position)),), child[2], child[3])
        if child[0] == f"{_C}order"
        else child
        for child in children
    )
    return (tag, attributes, text, children)


def _child_value(node: Any, tag: str) -> str | None:
    for child in node[3]:
        if child[0] == tag:
            return dict(child[1]).get("val")
    return None


def _carries_nothing(node: Any) -> bool:
    """True for elements that change nothing when absent: empty effects, lines, and runs."""
    tag, attributes, _, children = node
    if tag in _TEXT_PROPERTIES:
        return _bare(node)
    if tag in {f"{_A}effectLst", f"{_A}ln"} or local_name(tag) == "avLst":
        return not attributes and not children
    if tag == f"{_A}r":
        return all(child[0] == f"{_A}t" and not child[2] for child in children)
    return False


def _bare(node: Any) -> bool:
    """True for text properties with no settings anywhere in them."""
    _, attributes, text, children = node
    return not attributes and not text and all(_bare(child) for child in children)


def _keep_settings(chart: Any, source: Any) -> None:
    rounded = source.find(f"{_C}roundedCorners")
    if rounded is not None:
        chart.roundedCorners = rounded.get("val", "1") in {"1", "true"}
    style = next(
        (child for child in _children(source) if child.tag == f"{_C}style"),
        None,
    )
    if style is not None and style.get("val", "").isdigit():
        chart.style = int(style.get("val"))
    title = source.find(f"{_C}chart/{_C}title")
    if title is not None and title.find(f"{_C}tx") is None and chart.title is not None:
        # openpyxl fills an automatic title with empty text, which would hide it.
        chart.title.tx = None
    plot = source.find(f"{_C}chart/{_C}plotArea")
    if plot is None:
        return
    from openpyxl.chart.plotarea import DataTable, PlotArea
    from openpyxl.chart.shapes import GraphicalProperties

    # openpyxl reads the plot area's layout but not its fill, line, or data table.
    for tag, kind in (("spPr", GraphicalProperties), ("dTable", DataTable)):
        element = plot.find(f"{_C}{tag}")
        if element is not None:
            setattr(chart.plot_area, tag, kind.from_tree(element))
    if not chart.axId:
        _bind_axes(chart, plot, PlotArea)


def _bind_axes(chart: Any, plot: Any, plot_area: Any) -> None:
    """Gives a chart its saved axes. openpyxl drops an area chart's axis ids when reading it."""
    axes = {axis.axId: axis for axis in plot_area.from_tree(plot)._axes}
    kind = plot.find(f"{_C}{chart.tagname}")
    for element in kind.findall(f"{_C}axId") if kind is not None else []:
        axis = axes.get(int(element.get("val", "-1")))
        attribute = {"catAx": "x_axis", "dateAx": "x_axis", "valAx": "y_axis"}.get(
            getattr(axis, "tagname", "")
        )
        # A chart type that can't hold the axis raises; the check after the save refuses it.
        if attribute:
            with suppress(TypeError):
                setattr(chart, attribute, axis)


def _drop_empty_runs(value: Any, seen: set[int]) -> None:
    """Removes the empty run openpyxl adds to each paragraph it reads.

    Saved again, the run reads back without text and the next save writes "None" in it.
    """
    from openpyxl.descriptors.serialisable import Serialisable
    from openpyxl.drawing.text import Paragraph

    if isinstance(value, list | tuple):
        for item in value:
            _drop_empty_runs(item, seen)
        return
    if not isinstance(value, Serialisable) or id(value) in seen:
        return
    seen.add(id(value))
    if isinstance(value, Paragraph):
        value.r = [run for run in value.r if run.t or run.rPr is not None]
    for element in value.__elements__:
        _drop_empty_runs(getattr(value, element, None), seen)


def _drop_empty_picture_defaults(image: Any) -> None:
    """Drops the empty geometry list and line openpyxl adds to a picture it read."""
    from openpyxl.drawing.line import LineProperties

    properties = getattr(getattr(image.anchor, "pic", None), "spPr", None)
    if properties is None:
        return
    geometry = properties.prstGeom
    if geometry is not None and geometry.avLst is not None and not geometry.avLst.gd:
        # openpyxl writes it without its namespace.
        geometry.avLst = None
    if properties.ln == LineProperties():
        properties.ln = None


def _chart_features(archive: zipfile.ZipFile, part: str) -> set[str]:
    root = _xml(archive, part)
    plot = root.find(f"{_C}chart/{_C}plotArea")
    kinds = [
        local_name(child.tag)
        for child in (plot if plot is not None else [])
        if child.tag.startswith(_C) and local_name(child.tag).endswith("Chart")
    ]
    features = set()
    if len(kinds) > 1:
        features.add("combination charts")
    elif not kinds or kinds[0] not in _QUALIFIED_PLOTS:
        features.add("charts other than column, bar, line, pie, and area charts")
    if root.find(f"{_C}pivotSource") is not None:
        features.add("pivot charts")
    if any(
        relationship.kind not in _CHART_STYLE_RELS
        for relationship in part_relationships(archive, part).values()
    ):
        features.add("shapes or data inside charts")
    return features


def _chart_parts(archive: zipfile.ZipFile, part: str) -> list[str]:
    relationships = part_relationships(archive, part)
    root = _xml(archive, part)
    parts = []
    for tag in ("absoluteAnchor", "oneCellAnchor", "twoCellAnchor"):
        for anchor in root.findall(f"{_XDR}{tag}"):
            for content in _anchor_contents_of(anchor):
                kind, target = _content_kind(content, relationships)
                if kind == "chart" and target:
                    parts.append(target)
    return parts


def _anchor_contents(root: Any) -> Iterator[Any]:
    for anchor in root:
        if anchor.tag in _ANCHORS:
            yield from _anchor_contents_of(anchor)
        elif anchor.tag == f"{_MC}AlternateContent":
            yield anchor


def _anchor_contents_of(anchor: Any) -> Iterator[Any]:
    for child in anchor:
        if child.tag not in _ANCHOR_PLACEMENT:
            yield child


def _content_kind(content: Any, relationships: dict[str, _Relationship]) -> tuple[str, str | None]:
    """Returns ("chart" or "picture", target part), or a feature name and None."""
    kind = local_name(content.tag)
    if content.tag == f"{_XDR}pic":
        blip = content.find(f"{_XDR}blipFill/{_A}blip")
        relationship = relationships.get(blip.get(f"{_R}embed", "")) if blip is not None else None
        if blip is None or blip.get(f"{_R}link") or relationship is None:
            return "linked pictures", None
        return "picture", relationship.target
    if content.tag == f"{_XDR}graphicFrame":
        data = content.find(f"{_A}graphic/{_A}graphicData")
        chart = data.find(f"{_C}chart") if data is not None else None
        if data is None or data.get("uri") != _CHART_URI or chart is None:
            return "SmartArt or other drawing objects", None
        relationship = relationships.get(chart.get(f"{_R}id", ""))
        if relationship is None or relationship.kind != _CHART:
            return "charts without their chart part", None
        return "chart", relationship.target
    return _DRAWING_FEATURES.get(kind, "drawing objects editing can't keep"), None


def _object_kind(anchor: Any) -> str:
    return "picture" if anchor.find(f"{_XDR}pic") is not None else "chart"


def _anchor_cell(anchor: Any) -> str:
    from openpyxl.utils.cell import get_column_letter

    start = anchor.find(f"{_XDR}from")
    if start is None:
        return "a fixed position"
    column = int(start.findtext(f"{_XDR}col") or 0)
    row = int(start.findtext(f"{_XDR}row") or 0)
    return f"{get_column_letter(column + 1)}{row + 1}"


def _drawings(archive: zipfile.ZipFile) -> Iterator[_Drawing]:
    """Yields each worksheet's drawing parts, in workbook and relationship order."""
    workbook = next(
        (
            relationship.target
            for relationship in part_relationships(archive, "").values()
            if relationship.kind == _OFFICE_DOCUMENT and relationship.target
        ),
        "xl/workbook.xml",
    )
    sheets = part_relationships(archive, workbook)
    for sheet in _xml(archive, workbook).iter(f"{_SPREADSHEET}sheet"):
        relationship = sheets.get(sheet.get(f"{_R}id", ""))
        if relationship is None or relationship.kind != _WORKSHEET or relationship.target is None:
            continue
        for drawing in part_relationships(archive, relationship.target).values():
            if drawing.kind == _DRAWING and drawing.target:
                yield _Drawing(sheet.get("name", ""), drawing.target)


def part_relationships(archive: zipfile.ZipFile, part: str) -> dict[str, _Relationship]:
    """Returns a part's relationships by id, in file order. External targets are None."""
    directory, filename = posixpath.split(part)
    rels = posixpath.join(directory, "_rels", f"{filename}.rels")
    if rels not in archive.NameToInfo:
        return {}
    relationships = {}
    for element in _xml(archive, rels).iter(f"{{{_PACKAGE_RELS}}}Relationship"):
        target = element.get("Target", "")
        internal = element.get("TargetMode") != "External" and target
        resolved = (
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(directory, target))
        )
        relationships[element.get("Id", "")] = _Relationship(
            element.get("Type", ""), resolved if internal else None
        )
    return relationships


def _digest(archive: zipfile.ZipFile, part: str) -> str:
    digest = hashlib.sha256()
    with archive.open(_info(archive, part)) as stream:
        while chunk := stream.read(_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def _info(archive: zipfile.ZipFile, part: str) -> zipfile.ZipInfo:
    try:
        return archive.getinfo(part)
    except KeyError:
        raise DocumentRequestError(f"The workbook is missing its part {name(part)!r}.") from None


def _read(archive: zipfile.ZipFile, part: str) -> bytes:
    info = _info(archive, part)
    if info.file_size > _MAX_PART_BYTES:
        raise DocumentRequestError("A chart or drawing in the workbook is too large to edit.")
    return archive.read(info)


def _xml(archive: zipfile.ZipFile, part: str) -> Any:
    from xml.etree.ElementTree import ParseError

    from defusedxml import DefusedXmlException
    from defusedxml.ElementTree import fromstring

    try:
        return fromstring(_read(archive, part), forbid_dtd=True)
    except (ParseError, DefusedXmlException):
        raise DocumentRequestError("A drawing part of the workbook isn't valid XML.") from None
