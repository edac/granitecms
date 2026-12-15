"""Validation, import and export for user-defined data tables."""
import csv
import html
import io
import json
import re
from datetime import date, datetime

from ..utils import identifier

TRUE = {"true", "yes", "y", "1", "on", "x"}
FALSE = {"false", "no", "n", "0", "off", ""}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


class ImportError_(ValueError):
    pass


_TAG = re.compile(r"<[a-zA-Z/!][^>]*>")


def rich_html(text):
    """A formatted-text value as HTML. Plain text (typed into a CSV, or left over from a
    Long text column) becomes one paragraph per line; an editor's empty document becomes ""."""
    text = str(text).strip()
    if not _TAG.search(text):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return "".join(f"<p>{html.escape(line, quote=False)}</p>" for line in lines)
    if "<img" not in text.lower() and not _TAG.sub("", text).replace("&nbsp;", " ").strip():
        return ""
    return text


def gallery_list(value):
    """A gallery value as a list of file names. Accepts a list, a JSON list, or names
    separated by commas, new lines or "|" (as a CSV cell would hold them)."""
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                value = json.loads(text)
            except ValueError:
                value = None
        if not isinstance(value, list):
            value = re.split(r"[\n,|]+", text)
    if not isinstance(value, (list, tuple)):
        return []
    return [name for name in (str(item).strip() for item in value if item is not None) if name]


def coerce(column, value):
    """Convert ``value`` to the column's type. Raises ValueError with a readable reason."""
    kind = column.get("type", "text")
    if kind == "gallery":
        value = gallery_list(value) or None
    if kind == "richtext" and value is not None and not isinstance(value, (dict, list)):
        value = rich_html(value)
    if isinstance(value, str):
        value = value.strip() if kind != "longtext" else value
    if value is None or value == "":
        if column.get("required"):
            raise ValueError(f"{column['label']} is required")
        return False if kind == "boolean" else None
    if kind == "gallery":
        return value
    if kind == "number":
        if isinstance(value, bool):
            raise ValueError(f"{column['label']} must be a number")
        if isinstance(value, (int, float)):
            return value
        text = str(value).replace(",", "")
        if not _NUMBER.match(text):
            raise ValueError(f"{column['label']} must be a number")
        return float(text) if "." in text else int(text)
    if kind == "boolean":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in TRUE:
            return True
        if text in FALSE:
            return False
        raise ValueError(f"{column['label']} must be yes or no")
    if kind == "date":
        text = str(value)[:10]
        try:
            date.fromisoformat(text)
        except ValueError:
            raise ValueError(f"{column['label']} must be a date (YYYY-MM-DD)") from None
        return text
    if kind == "select":
        options = column.get("options") or []
        if options and str(value) not in options:
            raise ValueError(f"{column['label']} must be one of: {', '.join(options)}")
        return str(value)
    if kind == "email" and "@" not in str(value):
        raise ValueError(f"{column['label']} must be an email address")
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return str(value)


def clean_row(columns, data, lenient=False):
    """Returns (clean_dict, [errors]). In lenient mode bad values are kept as text."""
    clean, errors = {}, []
    for column in columns:
        raw = (data or {}).get(column["key"])
        try:
            clean[column["key"]] = coerce(column, raw)
        except ValueError as exc:
            errors.append(str(exc))
            clean[column["key"]] = raw if lenient else None
    return clean, errors


def normalise_columns(columns):
    """Validate a posted column schema; guarantees unique, safe keys."""
    from ..models import COLUMN_TYPES
    valid = {t for t, _ in COLUMN_TYPES}
    result, seen = [], set()
    for column in columns or []:
        label = str(column.get("label") or "").strip()
        key = identifier(column.get("key") or label, "column")
        if not label:
            label = key.replace("_", " ").title()
        base, n = key, 2
        while key in seen:
            key, n = f"{base}_{n}", n + 1
        seen.add(key)
        kind = column.get("type") if column.get("type") in valid else "text"
        options = column.get("options") or []
        if isinstance(options, str):
            options = [o.strip() for o in options.split(",")]
        result.append({"key": key, "label": label[:120], "type": kind,
                       "required": bool(column.get("required")),
                       "options": [str(o) for o in options if str(o).strip()] if kind == "select" else []})
    return result


# ---- import ---------------------------------------------------------------
def parse_upload(filename, payload):
    """Returns (headers, records) where records is a list of dicts keyed by header."""
    text = payload.decode("utf-8-sig", errors="replace")
    if filename.lower().endswith(".json") or text.lstrip()[:1] in ("[", "{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ImportError_(f"Not valid JSON: {exc.msg} (line {exc.lineno})") from None
        if isinstance(data, dict):
            data = data.get("rows") if isinstance(data.get("rows"), list) else [data]
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            raise ImportError_("JSON must be a list of objects, or an object with a “rows” list.")
        headers = []
        for item in data:
            for key in item:
                if key not in headers and not str(key).startswith("_"):
                    headers.append(key)
        return headers, [{h: item.get(h) for h in headers} for item in data]
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise ImportError_("The file is empty.")
    headers = [h.strip() or f"Column {i + 1}" for i, h in enumerate(rows[0])]
    records = [{h: (row[i] if i < len(row) else "") for i, h in enumerate(headers)} for row in rows[1:]]
    return headers, records


def infer_type(values):
    values = [v for v in values if v not in (None, "")]
    if not values:
        return "text"
    if all(isinstance(v, bool) for v in values):
        return "boolean"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
        return "number"
    texts = [str(v).strip() for v in values]
    if all(_NUMBER.match(t.replace(",", "")) for t in texts):
        return "number"
    if all(t.lower() in ("true", "false", "yes", "no") for t in texts):
        return "boolean"
    if all(_DATE.match(t) for t in texts):
        return "date"
    if all(t.startswith(("http://", "https://")) for t in texts):
        return "url"
    if all(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", t) for t in texts):
        return "email"
    if any(len(t) > 160 or "\n" in t for t in texts):
        return "longtext"
    return "text"


def infer_columns(headers, records):
    return normalise_columns([
        {"label": header, "key": header, "type": infer_type([r.get(header) for r in records])}
        for header in headers])


# ---- export ---------------------------------------------------------------
def rows_as_dicts(table):
    keys = table.column_keys
    return [{key: (row.data or {}).get(key) for key in keys} for row in table.rows]


def export_csv(table):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(table.column_keys)
    for row in rows_as_dicts(table):
        writer.writerow(["" if row[k] is None else _plain(row[k]) for k in table.column_keys])
    return buffer.getvalue()


def export_json(table, pretty=True):
    return json.dumps(rows_as_dicts(table), indent=2 if pretty else None, ensure_ascii=False, default=str)


def _plain(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return value
