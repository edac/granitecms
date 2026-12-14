"""The `granitecms` command, run against a relocated root so nothing on the machine is touched."""
import os
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(bool(os.environ.get("TEST_DATABASE_URL")), reason="uses its own SQLite files")


def run(root, *args, check=True, env=None):
    environment = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "SECRET_KEY")}
    environment.update({"GRANITECMS_ENV": str(root / "etc/granitecms/granitecms.env"),
                        "GRANITECMS_DATA": str(root / "var/lib/granitecms"), **(env or {})})
    result = subprocess.run([sys.executable, "-m", "granitecms", *args], env=environment,
                            capture_output=True, text=True)
    if check:
        assert result.returncode == 0, result.stdout + result.stderr
    return result


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    root = tmp_path_factory.mktemp("root")
    out = run(root, "setup", "--root", str(root), "--proxy", "nginx", "--server-name", "cms.test").stdout
    return root, out


def test_setup_creates_a_working_installation(installed):
    root, out = installed
    env = root / "etc/granitecms/granitecms.env"
    data = root / "var/lib/granitecms"
    assert oct(env.stat().st_mode & 0o777) == "0o640"
    settings = env.read_text()
    assert "SECRET_KEY=" in settings and "change-me" not in settings
    assert f"sqlite:///{data}/granitecms.db" in settings
    for name in ("media", "exports", "tmp", "backups"):
        assert (data / name).is_dir()
    users = sqlite3.connect(data / "granitecms.db").execute("select username, role from users").fetchall()
    assert users == [("admin", "admin")]
    assert "Sign in as “admin” with this password" in out
    unit = (root / "etc/systemd/system/granitecms.service").read_text()
    assert "granitecms serve" in unit and f"EnvironmentFile={env}" in unit
    assert "cms.test" in (root / "etc/nginx/sites-available/granitecms").read_text()


def test_setup_again_keeps_settings_and_accounts(installed):
    root, _ = installed
    env = root / "etc/granitecms/granitecms.env"
    before = env.read_text()
    out = run(root, "setup", "--root", str(root)).stdout
    assert env.read_text() == before and "kept the existing settings" in out
    assert "with this password" not in out  # no second administrator


def test_doctor_passes_then_reports_a_weak_key(installed, tmp_path):
    root, _ = installed
    assert "All good." in run(root, "doctor", "--root", str(root)).stdout
    env = root / "etc/granitecms/granitecms.env"
    original = env.read_text()
    try:
        env.write_text("\n".join("SECRET_KEY=change-me-to-a-long-random-string" if line.startswith("SECRET_KEY=")
                                 else line for line in original.splitlines()))
        result = run(root, "doctor", "--root", str(root), check=False)
        assert result.returncode == 1 and "SECRET_KEY is missing" in result.stdout
    finally:
        env.write_text(original)


def test_backup_and_restore_round_trip(installed):
    root, _ = installed
    data = root / "var/lib/granitecms"
    (data / "media/keep.txt").write_text("original")
    archive = Path(run(root, "backup").stdout.strip().rsplit(" ", 1)[-1])
    assert oct(archive.stat().st_mode & 0o777) == "0o600"
    with tarfile.open(archive) as tar:
        assert {"manifest.json", "database.sqlite", "media/keep.txt"} <= set(tar.getnames())
    (data / "media/keep.txt").write_text("changed")
    run(root, "create-admin", "--username", "later", "--email", "", "--password", "a-long-passphrase-1")
    run(root, "restore", "--yes", str(archive))
    assert (data / "media/keep.txt").read_text() == "original"
    names = [r[0] for r in sqlite3.connect(data / "granitecms.db").execute("select username from users")]
    assert names == ["admin"]


def test_upgrade_backs_up_and_migrates(installed):
    root, _ = installed
    backups = root / "var/lib/granitecms/backups"
    before = len(list(backups.glob("*.tar.gz")))
    out = run(root, "upgrade", "--root", str(root)).stdout
    assert "database tables are up to date" in out and "All good." in out
    assert len(list(backups.glob("*.tar.gz"))) == before + 1


def test_adopt_moves_a_single_folder_installation(tmp_path):
    old, root = tmp_path / "old", tmp_path / "root"
    (old / "instance/media").mkdir(parents=True)
    (old / "instance/media/logo.txt").write_text("logo")
    (old / ".env").write_text(f"SECRET_KEY={'k' * 40}\nDATABASE_URL=sqlite:///{old}/instance/granitecms.db\n"
                              f"MEDIA_DIR={old}/instance/media\nGRANITE_BIND=127.0.0.1:8099\n")
    old_env = {"GRANITECMS_ENV": str(old / ".env"), "GRANITECMS_DATA": str(old / "instance")}
    run(root, "db", "upgrade", env=old_env)
    run(root, "create-admin", "--username", "boss", "--email", "", "--password", "a-long-passphrase-1", env=old_env)

    out = run(root, "adopt", "--from", str(old), "--root", str(root)).stdout
    assert "All good." in out
    settings = (root / "etc/granitecms/granitecms.env").read_text()
    data = root / "var/lib/granitecms"
    assert "MEDIA_DIR" not in settings and "GRANITE_BIND=127.0.0.1:8099" in settings
    assert f"DATABASE_URL=sqlite:///{data}/granitecms.db" in settings
    assert (data / "media/logo.txt").read_text() == "logo"
    assert sqlite3.connect(data / "granitecms.db").execute("select username from users").fetchall() == [("boss",)]
    assert (old / "instance/media/logo.txt").exists() and (old / ".env").exists()  # the old folder is untouched
    assert run(root, "adopt", "--from", str(old), "--root", str(root), check=False).returncode != 0
