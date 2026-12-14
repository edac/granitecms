"""Where configuration and data live.

Installed from a package:  /etc/granitecms/granitecms.env  and  /var/lib/granitecms/
Run from a source checkout: .env and instance/ beside the code (for development).
GRANITECMS_ENV and GRANITECMS_DATA override either.
"""
import os
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
SOURCE_ROOT = PACKAGE.parent
IS_CHECKOUT = (SOURCE_ROOT / "pyproject.toml").is_file()

SYSTEM_ENV = Path("/etc/granitecms/granitecms.env")
SYSTEM_DATA = Path("/var/lib/granitecms")


def env_file():
    override = os.environ.get("GRANITECMS_ENV")
    if override:
        return Path(override)
    return SOURCE_ROOT / ".env" if IS_CHECKOUT else SYSTEM_ENV


def data_dir():
    override = os.environ.get("GRANITECMS_DATA")
    if override:
        return Path(override)
    return SOURCE_ROOT / "instance" if IS_CHECKOUT else SYSTEM_DATA
