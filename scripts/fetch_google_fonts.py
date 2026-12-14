#!/usr/bin/env python3
"""Refresh the list of Google Fonts families offered in the theme font picker.

Writes granitecms/static/admin/data/google-fonts.json as a compact list of
[family, category, regular weights, italic weights, popularity rank].
Run it again whenever newly released families should appear in the picker.
"""
import json
import sys
import urllib.request
from pathlib import Path

SOURCE = "https://fonts.google.com/metadata/fonts"
DEST = Path(__file__).resolve().parent.parent / "granitecms/static/admin/data/google-fonts.json"
CATEGORIES = {"Sans Serif": "sans-serif", "Serif": "serif", "Display": "display",
              "Handwriting": "handwriting", "Monospace": "monospace"}


def weights(family, italic):
    """Weights that can be requested for this family, as sorted ints."""
    found = {int(key.rstrip("i")) for key in family.get("fonts", {})
             if key.endswith("i") == italic and key.rstrip("i").isdigit()}
    axis = next((a for a in family.get("axes", []) if a.get("tag") == "wght"), None)
    if axis and (found or not italic):
        low, high = int(axis["min"]), int(axis["max"])
        found |= {w for w in range(100, 1000, 100) if low <= w <= high}
    return sorted(found)


def main():
    source = sys.argv[1] if len(sys.argv) > 1 else None
    if source:
        raw = Path(source).read_text(encoding="utf-8")
    else:
        with urllib.request.urlopen(SOURCE, timeout=30) as response:
            raw = response.read().decode("utf-8")
    data = json.loads(raw[raw.index("{"):])
    rows = []
    for family in data["familyMetadataList"]:
        regular = weights(family, False)
        if not regular:
            continue
        category = CATEGORIES.get(family.get("category"), "display")
        rows.append([family["family"], category, regular, weights(family, True), family.get("popularity", 9999)])
    rows.sort(key=lambda row: row[0].lower())
    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_text(json.dumps(rows, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(rows)} families to {DEST}")


if __name__ == "__main__":
    main()
