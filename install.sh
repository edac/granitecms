#!/bin/sh
# GraniteCMS installer and updater.
#
#   sudo sh install.sh                  install (or update) and set up the service
#   sudo sh install.sh --no-setup       only install the program
#   sudo sh install.sh -- --database postgresql+psycopg://user:pass@localhost/granitecms --proxy apache
#
# Everything after "--" is passed to `granitecms setup`. The program goes into its own
# Python environment in $GRANITECMS_PREFIX (default /usr/local/lib/granitecms); settings
# live in /etc/granitecms and data in /var/lib/granitecms.
set -eu

PREFIX=${GRANITECMS_PREFIX:-/usr/local/lib/granitecms}
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -n "${GRANITECMS_PACKAGE:-}" ]; then PACKAGE=$GRANITECMS_PACKAGE
elif [ -f "$HERE/pyproject.toml" ]; then PACKAGE=$HERE      # run from a copy of the source
else PACKAGE=granitecms                                      # the released version
fi

SETUP=1
while [ $# -gt 0 ]; do
    case "$1" in
        --no-setup) SETUP=0; shift ;;
        --) shift; break ;;
        *) echo "Unknown option: $1 (options for setup go after --)" >&2; exit 2 ;;
    esac
done

[ "$(id -u)" -eq 0 ] || { echo "Run this with sudo." >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required (3.11 or newer)." >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is required." >&2; exit 1; }
python3 -c 'import venv, ensurepip' 2>/dev/null || {
    echo "Python's venv module is missing. On Debian or Ubuntu: sudo apt install python3-venv" >&2; exit 1; }

EXISTING=0
[ -f /etc/granitecms/granitecms.env ] && [ -x "$PREFIX/bin/granitecms" ] && EXISTING=1

if [ "$EXISTING" -eq 1 ] && [ "$SETUP" -eq 1 ]; then
    # Back up with the version that is running, before anything is replaced.
    "$PREFIX/bin/granitecms" upgrade --package "$PACKAGE"
    if [ $# -gt 0 ]; then
        echo "Note: GraniteCMS was already set up here, so this run only updated it and the" >&2
        echo "setup options ($*) were not used. To apply them: sudo granitecms setup $*" >&2
    fi
    exit 0
fi

echo "Installing GraniteCMS into $PREFIX"
[ -x "$PREFIX/bin/python" ] || python3 -m venv "$PREFIX"
"$PREFIX/bin/python" -m pip install --quiet --upgrade pip
"$PREFIX/bin/python" -m pip install --quiet --upgrade "$PACKAGE"
ln -sf "$PREFIX/bin/granitecms" /usr/local/bin/granitecms

if [ "$SETUP" -eq 1 ]; then
    exec "$PREFIX/bin/granitecms" setup "$@"
fi
echo "Installed $("$PREFIX/bin/granitecms" --version). Next: sudo granitecms setup"
