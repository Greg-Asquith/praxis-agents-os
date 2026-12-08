# apps/api/services/files/svg.py

"""Clean an SVG so it's safe to store as a File and show as an image.

An SVG is a document that can run scripts and load other resources. Cleaning
keeps the drawing elements on an allowlist and removes everything else, so a
stored SVG holds no scripts, event handlers, links, style sheets, animation,
or references outside itself.
"""

import re

# Serialising only; untrusted input is parsed with defusedxml.
from xml.etree import ElementTree as ET

from core.exceptions.general import AppValidationError

SVG_CONTENT_TYPE = "image/svg+xml"
_SVG = "http://www.w3.org/2000/svg"
_XLINK = "http://www.w3.org/1999/xlink"
_XML = "http://www.w3.org/XML/1998/namespace"
_ELEMENTS = frozenset(
    {
        "svg", "g", "defs", "symbol", "use", "title", "desc", "path", "rect", "circle",
        "ellipse", "line", "polyline", "polygon", "text", "tspan", "image", "linearGradient",
        "radialGradient", "stop", "clipPath", "mask", "pattern", "marker", "filter", "feBlend",
        "feColorMatrix", "feComponentTransfer", "feComposite", "feFlood", "feFuncA", "feFuncB",
        "feFuncG", "feFuncR", "feGaussianBlur", "feMerge", "feMergeNode", "feMorphology",
        "feOffset", "feDropShadow",
    }
)  # fmt: skip
# An embedded raster layer; any other image source could load from elsewhere.
_EMBEDDED_IMAGE = re.compile(r"data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=\s]+\Z")
_URL = re.compile(r"url\(\s*(['\"]?)\s*([^)]*)", re.IGNORECASE)
# Escapes, at-rules, image loaders, and legacy script hooks have no place in a presentation value.
_UNSAFE_VALUE = re.compile(
    r"[\\@]|javascript:|expression\(|image(-set)?\(|cross-fade\(|element\(|-moz-binding|behavior:",
    re.IGNORECASE,
)
_LENGTH = re.compile(r"\s*(\d+(?:\.\d+)?)\s*(?:px)?\s*\Z")
# A drawing needs far less; the limits bound the time cleaning takes and how deep serialising recurses.
MAX_SVG_BYTES = 2 * 1024 * 1024
_MAX_ELEMENTS = 20_000
_MAX_DEPTH = 64

ET.register_namespace("", _SVG)
ET.register_namespace("xlink", _XLINK)


def clean_svg(content: bytes) -> tuple[bytes, int, int]:
    """Return the cleaned SVG with its width and height, or refuse one that isn't an SVG."""
    from defusedxml import DefusedXmlException
    from defusedxml.ElementTree import fromstring

    if len(content) > MAX_SVG_BYTES:
        raise AppValidationError("The SVG is too large", field="content")
    try:
        root = fromstring(content, forbid_dtd=False, forbid_entities=True, forbid_external=True)
    except (ET.ParseError, DefusedXmlException, ValueError):
        raise AppValidationError("The SVG isn't valid", field="content") from None
    if root.tag != f"{{{_SVG}}}svg":
        raise AppValidationError("The SVG isn't valid", field="content")
    _clean(root)
    width, height = _size(root)
    return ET.tostring(root, encoding="utf-8"), width, height


def require_clean_svg(content: bytes) -> None:
    """Refuse SVG content that cleaning would change, so nothing uncleaned reaches storage."""
    cleaned, _width, _height = clean_svg(content)
    if cleaned != content:
        raise AppValidationError(
            "The SVG holds content that can't be stored, such as scripts or outside links",
            field="content",
        )


def _clean(root: ET.Element) -> None:
    pending = [(root, 1)]
    kept_count = 1
    while pending:
        element, depth = pending.pop()
        kept: list[ET.Element] = []
        for child in element:
            namespace, _, name = (
                child.tag[1:].partition("}") if child.tag[0] == "{" else ("", "", "")
            )
            if namespace == _SVG and name in _ELEMENTS:
                kept.append(child)
            elif child.tail:
                # The element's own text goes with it; the text after it stays in the parent.
                if kept:
                    kept[-1].tail = (kept[-1].tail or "") + child.tail
                else:
                    element.text = (element.text or "") + child.tail
        element[:] = kept
        kept_count += len(kept)
        if kept_count > _MAX_ELEMENTS or (kept and depth == _MAX_DEPTH):
            raise AppValidationError("The SVG is too complex", field="content")
        pending.extend((child, depth + 1) for child in kept)
        # A carriage return would come back as a line feed, so cleaning twice would differ.
        element.text = _line_feeds(element.text)
        element.tail = _line_feeds(element.tail)
        is_image = element.tag == f"{{{_SVG}}}image"
        for key, value in list(element.attrib.items()):
            if not _attribute_allowed(key, value, is_image=is_image):
                del element.attrib[key]


def _line_feeds(text: str | None) -> str | None:
    return text.replace("\r\n", "\n").replace("\r", "\n") if text else text


def _attribute_allowed(key: str, value: str, *, is_image: bool) -> bool:
    namespace, _, name = key[1:].partition("}") if key.startswith("{") else ("", "", key)
    if namespace not in ("", _XLINK, _XML) or name.lower().startswith("on"):
        return False
    if namespace == _XML:
        return name in ("lang", "space")
    if name == "href":
        if is_image:
            return _EMBEDDED_IMAGE.match(value) is not None
        return value.startswith("#")
    if namespace == _XLINK:
        return False
    if _UNSAFE_VALUE.search(value):
        return False
    # A paint, clip, mask, or filter may point only at an element in this file.
    return all(target.startswith("#") for _quote, target in _URL.findall(value))


def _size(root: ET.Element) -> tuple[int, int]:
    box = (root.get("viewBox") or "").replace(",", " ").split()
    try:
        width, height = (float(box[2]), float(box[3])) if len(box) == 4 else (0.0, 0.0)
    except ValueError:
        width = height = 0.0
    if width <= 0 or height <= 0:
        sides = [_LENGTH.match(root.get(side) or "") for side in ("width", "height")]
        if not all(sides):
            raise AppValidationError("The SVG has no size", field="content")
        width, height = (float(side.group(1)) for side in sides if side)
    if not (1 <= width <= 100_000 and 1 <= height <= 100_000):
        raise AppValidationError("The SVG has no size", field="content")
    return round(width), round(height)
