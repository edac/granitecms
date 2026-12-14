# GraniteCMS

A CMS for small teams. Signed-in staff build pages from blocks or code, manage
themes and styles, keep small data tables that act as a database, and publish the
whole site as static files that any web server can host.

## What it does

- **Pages** — a page tree with drag-to-reorder and nesting. Each page is edited
  either with the block builder (sections, columns, hero, cards, rich text,
  images, data lists and more) or as HTML + Jinja, with a live preview either way.
  Saving keeps a draft; **Publish** is what the export uses. Every save and
  publish is kept in the page history and can be restored.
- **Themes** — design tokens (colours, fonts, sizes, emitted as CSS variables),
  layouts, partials and stylesheets, each with history. Themes can be duplicated,
  exported to a `.theme.json` file and imported elsewhere.
- **Components** — your own block types: a list of fields plus a template.
- **Data tables** — a spreadsheet-style grid with typed columns, CSV/JSON import
  and export. Tables can be listed on pages, looped over in code, and bound to a
  **collection page** that generates one page per row.
- **Media** — uploads with alt text and a picker used by blocks and tables.
- **Static export** — published pages, `assets/theme.css`, media, each table as
  `data/<table>.json`, `404.html` and `sitemap.xml`, written straight into the
  export folder as a complete website.
- **Users** — local accounts with three roles: Admin, Editor, Viewer.

## Install

Needs Linux with systemd and Python 3.11 or newer (`sudo apt install python3-venv` on
Debian or Ubuntu). From a copy of this repository:

```bash
sudo sh install.sh
```

That installs the program into `/usr/local/lib/granitecms`, creates the `granitecms`
service account, writes the settings, creates the database and the first administrator
(the password is printed once), and starts the service on `http://127.0.0.1:8000`.

Options for the setup step go after `--`:

```bash
sudo sh install.sh -- --proxy apache --server-name cms.example.org
sudo sh install.sh -- --database postgresql+psycopg://granitecms:secret@localhost/granitecms
```

| Where | What |
|---|---|
| `/etc/granitecms/granitecms.env` | Settings (secret key, database, listen address) |
| `/var/lib/granitecms/` | Uploads, exports, backups and the SQLite database |
| `/usr/local/lib/granitecms/` | The program, in its own Python environment |

**Database.** The default is a SQLite file, which suits a small team and needs no
database server. For PostgreSQL or MySQL/MariaDB create an empty database and pass its
URL with `--database` (MySQL also needs `pip install "granitecms[mysql]"` in the
program's environment). The test suite runs on SQLite and PostgreSQL; MySQL is not
verified yet.

**Reverse proxy.** Keep the app on 127.0.0.1 and put Apache or nginx in front with
HTTPS. `--proxy apache` or `--proxy nginx` writes a starting site file. The proxy must
send `X-Forwarded-Proto`; on HTTPS the CMS then marks its cookies Secure and sends an
HSTS header by itself.

## Updating

```bash
sudo sh install.sh            # from an updated copy of the repository
```

When a site is already set up this takes a backup, installs the new version, applies
database changes, restarts the service and runs the checks. If the database changes
fail, the service keeps running the old version and the backup is named in the output.

## Commands

| Command | Purpose |
|---|---|
| `sudo granitecms doctor` | Check settings, permissions, database, service and proxy |
| `sudo granitecms upgrade` | Back up, apply database changes, restart (run by `install.sh`) |
| `sudo -u granitecms granitecms backup` | Save database and uploads to `/var/lib/granitecms/backups` (keeps 10) |
| `sudo -u granitecms granitecms restore FILE` | Replace database and uploads from a backup (stop the service first) |
| `sudo -u granitecms granitecms create-admin` | Create an administrator, or reset one's password |
| `sudo -u granitecms granitecms export` | Run a static export (for cron); exits non-zero on failure |
| `sudo granitecms adopt --from DIR` | Move an old single-folder install (`.env` + `instance/`) to the standard layout |
| `sudo granitecms setup` | First-time setup; safe to run again, it keeps existing settings |

Backups hold password hashes and are written readable only by the service account.
Copy them off the machine: a backup on the same disk does not survive losing the disk.

## Templates

Page source, HTML blocks, layouts, partials and components are Jinja templates
rendered in a sandbox. Text fields in blocks may also contain expressions.

| Variable | Meaning |
|---|---|
| `site.name`, `site.tagline`, `site.base_url` | Site settings |
| `page.title`, `page.url`, `page.description`, `page.is_home` | Current page |
| `nav` | Menu items: `title`, `url`, `active`, `children` |
| `tables.<key>` | Rows of a data table; each row has its columns plus `_id` and `_url` |
| `row` | On collection pages, the current row |
| `media_url('file.jpg')` | Address of an uploaded file |
| `url_for_page('about')` | Address of a page by slug, id or path |
| `{% include "header" %}` | Include a partial |
| `content`, `head_tags` | Layouts only: the page body, and the stylesheet/meta tags |

Write links as root-relative addresses (`/about/`). The preview and the exporter
rewrite them to suit where the page is served; **Settings → Link style** chooses
root-relative, relative (works from a folder or sub-directory) or absolute.

## Export folder

An admin sets the folder under **Settings → Export folder** (for example
`/var/www/html`); blank uses `EXPORT_DIR` (default `instance/exports`).

- The site is written directly into that folder. Any existing file with the same
  name as an exported file, such as `index.html`, is overwritten.
- Files from the previous export that are no longer part of the site are removed.
  The exporter tracks what it wrote in `.granitecms-export.json`; files it did not
  write are never deleted.
- The account running gunicorn needs write access to the folder, e.g.
  `sudo chown -R <cms-user> /var/www/html`.
- If a template fails to render, nothing is written.
- Publishing or unpublishing a page (in the editor or in bulk from the page list)
  exports the whole site to this folder straight away. Turn that off under
  **Settings → Export the site automatically…** to export only from the Static
  export screen. Other changes (themes, data tables, deleting a page) still need
  the Export button.
- Exports run one at a time; a second one waits for the first to finish.

## Header

**Header** (under Design) lets editors put a logo from the Media library in the
navigation bar, set its height, and show or hide the site name beside it. It is
site-wide content (`site.header` in templates), so it carries across themes. A theme
whose `header` partial was hand-edited keeps its own header until someone presses
**Use the standard header** on that screen.

## Footer

**Footer** (under Design) is a form for the site footer: logos picked from the Media
library (each with an organisation name and optional link), a list of links, and
footer text. Editors and admins can change it; no code is needed. Themes show it
through `site.footer` in their `footer` partial. A theme whose footer partial was
hand-edited keeps its own footer until someone presses **Use the standard footer**
on that screen. Where the footer sits on the page is **Settings → Footer position**.

## Fonts

Font tokens on a theme's **Design tokens** tab have a **Browse…** button that lists
every Google Fonts family (searchable, by style or popularity). Pages then load the
chosen families from `fonts.googleapis.com`, so visitors' browsers contact Google.
The list is a snapshot in `granitecms/static/admin/data/google-fonts.json`; refresh
it with `python3 scripts/fetch_google_fonts.py`.

## Roles

| | Viewer | Editor | Admin |
|---|---|---|---|
| Browse content, previews, export logs | ✓ | ✓ | ✓ |
| Create, edit, publish, delete content; run exports | | ✓ | ✓ |
| Manage users and settings | | | ✓ |

## Security notes

- All requests need a signed-in session; every change needs a CSRF token.
- User-authored templates run in Jinja's sandbox, separate from the admin's own templates.
- Uploaded files are served with a restrictive Content-Security-Policy and script
  file types are refused.
- Sign-in is throttled: five wrong passwords for one account from one address block
  that pair for 15 minutes (30 per address or per account overall). Failed and blocked
  attempts are written to the service log with the address.
- Passwords need at least 10 characters and common ones are refused. Changing a
  password, or deactivating an account, ends that account's other sessions at once.
- Every response carries `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`
  and, over HTTPS, `Strict-Transport-Security`; admin screens are sent `no-store`.
- `X-Forwarded-For` and `X-Forwarded-Proto` are believed only from a proxy on the same
  machine. Set `TRUSTED_PROXIES` in `.env` if the proxy runs elsewhere (a container, say).
- Uploaded SVG files have scripts, event handlers and embedded HTML removed; files
  that cannot be parsed are refused.
- The export folder cannot be a system folder, a home folder or the CMS itself.
- Not included yet: two-factor sign-in and password reset by email (an administrator
  resets passwords on the Users screen).
- The site preview is isolated from the admin. Preview pages are served sandboxed
  (`Content-Security-Policy: sandbox`, and a `sandbox` attribute on every preview
  frame), so scripts in a page cannot read the admin, use the viewer's sign-in or
  navigate the admin away. Because a sandboxed page sends no sign-in cookie, preview
  addresses carry a signed pass (`/preview/t/<pass>/...`) that lasts 12 hours, opens
  only the preview, and stops working when the account is deactivated or its password
  changes. One visible difference: a page script that uses `localStorage` or cookies
  is stopped in the preview (the page editor says so) but runs on the exported site.
- **Editors are trusted with the public site.** They can put HTML and JavaScript into
  pages that visitors will run. Give Editor access only to people you would also
  trust with the public website.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cp .env.example .env
.venv/bin/granitecms db upgrade && .venv/bin/granitecms seed && .venv/bin/granitecms create-admin
.venv/bin/granitecms run --debug                   # http://127.0.0.1:5000
.venv/bin/pytest                                   # SQLite in memory
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost/granitecms_test .venv/bin/pytest
```

A source checkout keeps its settings in `.env` and its data in `instance/`, so it never
touches an installed site on the same machine.

After changing models: `granitecms db migrate -m "what changed"`, review the file in
`granitecms/migrations/versions/`, then `granitecms db upgrade`.

Layout: `granitecms/models` (tables), `granitecms/services` (renderer, block
registry, exporter, backups, checks), `granitecms/blueprints` (routes),
`granitecms/manage.py` (the `granitecms` command), `granitecms/templates/admin` and
`granitecms/static/admin` (interface).

## Licence

MIT. See `LICENSE`.
