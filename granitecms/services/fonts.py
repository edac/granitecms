"""Google Fonts support: recognise the families a theme uses and build the stylesheet link for them."""
import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

CATALOG = Path(__file__).resolve().parent.parent / "static/admin/data/google-fonts.json"
WANTED_WEIGHTS = (400, 500, 600, 700)
FALLBACKS = {
    "sans-serif": "system-ui, -apple-system, 'Segoe UI', Arial, sans-serif",
    "serif": "Georgia, 'Times New Roman', serif",
    "monospace": "ui-monospace, Menlo, Consolas, monospace",
    "display": "system-ui, sans-serif",
    "handwriting": "cursive",
}


@lru_cache(maxsize=1)
def catalog():
    """{lower-case family: (family, category, regular weights, italic weights)}"""
    try:
        rows = json.loads(CATALOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {row[0].lower(): (row[0], row[1], row[2], row[3]) for row in rows}


def first_family(stack):
    """The first font named in a CSS font-family value, without quotes."""
    first = str(stack or "").split(",")[0].strip()
    return re.sub(r"\s+", " ", first.strip("'\" "))


def stack_for(family):
    """CSS font-family value for a Google family, with a sensible fallback."""
    entry = catalog().get(family.lower())
    if entry is None:
        return family
    return f"'{entry[0]}', {FALLBACKS.get(entry[1], 'sans-serif')}"


def _weights(available, extra):
    chosen = [w for w in available if w in WANTED_WEIGHTS or w in extra]
    return chosen or available[:4]


def google_fonts_url(tokens):
    """Stylesheet URL loading every Google family used by the theme's font tokens, or ""."""
    tokens = tokens or []
    # A weight token such as heading-weight: 800 has to be loaded too, or the browser fakes it.
    extra = set()
    for token in tokens:
        if "weight" in str(token.get("name", "")):
            match = re.fullmatch(r"\s*([1-9]00)\s*", str(token.get("value", "")))
            if match:
                extra.add(int(match.group(1)))
    families = {}
    for token in tokens:
        if token.get("type") != "font":
            continue
        entry = catalog().get(first_family(token.get("value")).lower())
        if entry:
            families[entry[0]] = entry
    parts = []
    for name in sorted(families):
        _, _, regular, italic = families[name]
        regular = _weights(regular, extra)
        italic = [w for w in italic if w in regular]
        if italic:
            spec = ";".join([f"0,{w}" for w in regular] + [f"1,{w}" for w in italic])
            parts.append(f"family={quote_plus(name)}:ital,wght@{spec}")
        elif regular == [400]:
            parts.append(f"family={quote_plus(name)}")
        else:
            parts.append(f"family={quote_plus(name)}:wght@{';'.join(str(w) for w in regular)}")
    if not parts:
        return ""
    return "https://fonts.googleapis.com/css2?" + "&".join(parts) + "&display=swap"
