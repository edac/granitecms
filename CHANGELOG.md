# Changelog

Versions follow [semantic versioning](https://semver.org). Entries marked **Breaking**
need action when upgrading.

## 0.3.0 (2026-12-14)

### Added
- Hero block: optional background image, with a setting to darken it so the text stays readable.

### Changed
- `install.sh` says so when setup options are given on a machine that is already set up,
  instead of ignoring them silently.

## 0.2.0 (2026-12-14)

### Added
- `granitecms` command: `setup`, `upgrade`, `backup`, `restore`, `doctor`, `serve`, and
  `adopt` for moving a single-folder installation to the standard layout.
- `install.sh`, which installs or updates the program and runs setup.
- Standard layout: settings in `/etc/granitecms/granitecms.env`, data in `/var/lib/granitecms`.
- SQLite as the default database for new installations.
- Isolated (sandboxed) site preview with signed preview addresses.
- Sign-in throttling, security headers, HTTPS-aware cookies, SVG cleaning on upload.
- Header and Footer screens, Google Fonts picker, automatic export on publish.

### Changed
- **Breaking:** migrations moved into the package. Use `granitecms db upgrade`
  (or `granitecms upgrade`) instead of `flask db upgrade` with `FLASK_APP=wsgi`.
- **Breaking:** the service refuses to start while `SECRET_KEY` is an example value.
- Passwords need at least 10 characters. Existing passwords keep working.
- Changing a password or deactivating an account ends that account's other sessions.

## 0.1.0

First internal version.
