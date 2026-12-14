#!/usr/bin/env bash
# Download pinned front-end libraries into granitecms/static/vendor.
# If scripts/vendor.sha256 exists the downloads are verified against it;
# run with --update-checksums to regenerate it after bumping a version.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/granitecms/static/vendor"
SUMS="$ROOT/scripts/vendor.sha256"
CDN="https://unpkg.com"

HTMX=2.0.4
ALPINE=3.14.9
SORTABLE=1.15.6
CODEMIRROR=5.65.18
QUILL=2.0.3

fetch() { # url, relative destination
  mkdir -p "$(dirname "$DEST/$2")"
  curl -fsSL --retry 3 "$1" -o "$DEST/$2"
  echo "  $2"
}

echo "Fetching vendor assets into $DEST"
fetch "$CDN/htmx.org@$HTMX/dist/htmx.min.js"            htmx.min.js
fetch "$CDN/alpinejs@$ALPINE/dist/cdn.min.js"           alpine.min.js
fetch "$CDN/sortablejs@$SORTABLE/Sortable.min.js"       sortable.min.js
fetch "$CDN/quill@$QUILL/dist/quill.js"                 quill/quill.js
fetch "$CDN/quill@$QUILL/dist/quill.snow.css"           quill/quill.snow.css

CM="$CDN/codemirror@$CODEMIRROR"
fetch "$CM/lib/codemirror.js"                           codemirror/codemirror.js
fetch "$CM/lib/codemirror.css"                          codemirror/codemirror.css
fetch "$CM/theme/material-darker.css"                   codemirror/material-darker.css
for mode in xml javascript css htmlmixed jinja2; do
  fetch "$CM/mode/$mode/$mode.js"                       "codemirror/mode-$mode.js"
done
fetch "$CM/addon/mode/overlay.js"                       codemirror/addon-overlay.js
fetch "$CM/addon/edit/closetag.js"                      codemirror/addon-closetag.js
fetch "$CM/addon/edit/closebrackets.js"                 codemirror/addon-closebrackets.js
fetch "$CM/addon/edit/matchbrackets.js"                 codemirror/addon-matchbrackets.js
fetch "$CM/addon/selection/active-line.js"              codemirror/addon-active-line.js

cd "$DEST"
if [[ "${1:-}" == "--update-checksums" || ! -f "$SUMS" ]]; then
  find . -type f | sort | xargs sha256sum > "$SUMS"
  echo "Wrote checksums to $SUMS"
else
  sha256sum --quiet -c "$SUMS" && echo "Checksums OK"
fi
