"""Remove anything from an uploaded SVG that could run script when the file is opened directly."""
import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
BLOCKED = {"script", "foreignobject", "iframe", "object", "embed", "handler", "listener", "set", "meta"}
_URL_ATTRS = {"href", "src", "action", "formaction", "from", "to", "values"}
_BAD_URL = re.compile(r"^\s*(javascript|vbscript|data\s*:\s*text/html)", re.I)


class UnsafeSvg(ValueError):
    pass


def _local(name):
    return name.rsplit("}", 1)[-1].lower() if isinstance(name, str) else ""


def sanitize_svg(data):
    """Returns (bytes, changed). Raises UnsafeSvg when the file cannot be made safe."""
    head = data[:4096].lower()
    if b"<!entity" in data.lower() or (b"<!doctype" in head and b"[" in head.split(b"<!doctype", 1)[1].split(b">", 1)[0]):
        raise UnsafeSvg("it declares XML entities")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise UnsafeSvg("it is not a well-formed SVG file")
    if _local(root.tag) != "svg":
        raise UnsafeSvg("it is not an SVG image")
    changed = False
    for parent in list(root.iter()):
        for child in list(parent):
            if _local(child.tag) in BLOCKED:
                parent.remove(child)
                changed = True
    for element in root.iter():
        for name in list(element.attrib):
            local = _local(name)
            value = "".join(element.attrib[name].split())
            if local.startswith("on") or (local in _URL_ATTRS and _BAD_URL.match(value)) or (
                    local == "style" and re.search(r"javascript:|expression\(|@import", value, re.I)):
                del element.attrib[name]
                changed = True
        if _local(element.tag) == "style" and element.text and re.search(r"javascript:|@import|expression\(", element.text, re.I):
            element.text = ""
            changed = True
    if not changed:
        return data, False
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), True
