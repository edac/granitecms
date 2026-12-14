# GraniteCMS

An internal CMS served by Flask and gunicorn. Signed-in staff build pages from
blocks or code, manage themes and styles, keep small data tables that act as a
database, and export the whole site as static files.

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

## Setup

Requires Python 3.11+ and PostgreSQL (MySQL/MariaDB also supported).

```bash
sudo apt install python3-venv postgresql
sudo -u postgres createuser granitecms --pwprompt
sudo -u postgres createdb granitecms --owner granitecms

cd /opt/granitecms
python3 -m venv .venv
.venv/bin/pip install -e .            # add ".[mysql]" for MySQL, ".[dev]" for tests
cp .env.example .env                  # set SECRET_KEY and DATABASE_URL
./scripts/fetch_vendor.sh             # only if granitecms/static/vendor is missing

export FLASK_APP=wsgi
.venv/bin/flask db upgrade            # create the tables
.venv/bin/flask create-admin          # prompts for username and password
.venv/bin/flask seed                  # optional: default theme and sample pages
```

Run it:

```bash
.venv/bin/gunicorn -c gunicorn.conf.py wsgi:app     # http://127.0.0.1:8000
```

`deploy/granitecms.service` is a systemd unit and `deploy/nginx.conf.example` a
reverse-proxy example. The proxy must send `X-Forwarded-Proto` (both examples do); on
HTTPS the CMS then marks its cookies Secure and sends an HSTS header by itself.
The service refuses to start while `SECRET_KEY` is missing or still the example value.

### MySQL / MariaDB

Set `DATABASE_URL=mysql+pymysql://user:pass@localhost/granitecms?charset=utf8mb4`
and install with `.venv/bin/pip install -e ".[mysql]"`. The schema only uses
portable column types, but the test suite has been run against PostgreSQL and
SQLite, not MySQL.

## Commands

| Command | Purpose |
|---|---|
| `flask db upgrade` | Apply database migrations |
| `flask create-admin` | Create an administrator, or reset one's password |
| `flask seed` | Add the default theme and sample content to an empty site |
| `flask export` | Run a static export (for cron or deploy scripts); exits non-zero on failure |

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
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest                                   # SQLite in memory
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost/granitecms_test .venv/bin/pytest
.venv/bin/gunicorn -c gunicorn.conf.py --reload wsgi:app
```

After changing models: `flask db migrate -m "what changed"`, review the file in
`migrations/versions/`, then `flask db upgrade`.

Layout: `granitecms/models` (tables), `granitecms/services` (renderer, block
registry, exporter, table import/export, revisions), `granitecms/blueprints`
(routes), `granitecms/templates/admin` and `granitecms/static/admin` (interface).
