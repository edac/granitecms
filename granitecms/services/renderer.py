"""Turns pages into HTML. Preview and static export both go through here."""
import hashlib
import posixpath
import re
from types import SimpleNamespace

from jinja2 import FunctionLoader, TemplateSyntaxError
from jinja2.sandbox import ImmutableSandboxedEnvironment
from markupsafe import Markup, escape

from ..extensions import db
from ..models import DataTable, Layout, Page, Partial, Stylesheet, Theme, all_settings, get_setting
from ..models.page import CONTENT_FIELDS, ROW_TOKEN
from ..utils import slugify, utcnow
from .blocks import block_registry
from .fonts import google_fonts_url
from .preview_access import preview_base
from . import social
from .defaults import BLANK_LAYOUT, CORE_CSS, FOOTER_LOGO_ALIGN, FOOTER_MODES

THEME_CSS_PATH = "/assets/theme.css"

_URL_ATTR = re.compile(r"""((?:href|src|action|poster)\s*=\s*)(["'])(/(?!/)[^"']*)\2""", re.I)
_CSS_URL = re.compile(r"""(url\(\s*)(["']?)(/(?!/)[^)"']*)\2(\s*\))""", re.I)
_TEMPLATE_HINT = re.compile(r"{{|{%")

PREVIEW_SCRIPT = """<style>[data-block]{cursor:default}[data-block].g-selected{outline:2px solid #2563eb;outline-offset:2px}body.g-editing [data-block]:hover{outline:1px dashed #2563eb;outline-offset:2px}</style>
<script>(function(){if(window.parent===window)return;var editing=window.name==='granite-editor';if(editing)document.body.classList.add('g-editing');
function send(m){try{parent.postMessage(m,'*')}catch(e){}}
document.addEventListener('click',function(e){var a=e.target.closest('a');if(editing&&a)e.preventDefault();if(!editing)return;var b=e.target.closest('[data-block]');if(b)send({type:'granite:select',id:b.getAttribute('data-block')});},true);
var ok=/^--[A-Za-z0-9_-]+$/;
window.addEventListener('message',function(e){if(e.source!==window.parent)return;var d=e.data||{},root=document.documentElement;
if(d.type==='granite:highlight'){document.querySelectorAll('.g-selected').forEach(function(n){n.classList.remove('g-selected')});if(!d.id)return;var n=document.querySelector('[data-block="'+String(d.id).replace(/[^A-Za-z0-9_-]/g,'')+'"]');if(n){n.classList.add('g-selected');if(d.scroll)n.scrollIntoView({block:'nearest',behavior:'smooth'});}}
else if(d.type==='granite:scroll'){window.scrollTo(0,d.y==='bottom'?root.scrollHeight:(+d.y||0));}
else if(d.type==='granite:vars'){(d.set||[]).forEach(function(p){if(ok.test(p[0]))root.style.setProperty(p[0],String(p[1]))});(d.remove||[]).forEach(function(k){if(ok.test(k))root.style.removeProperty(k)});}
else if(d.type==='granite:font'){var h=String(d.href||'');if(h.indexOf('https://fonts.googleapis.com/')!==0)return;var links=document.querySelectorAll('link[data-g-font]');for(var i=0;i<links.length;i++){if(links[i].href===h)return;}var l=document.createElement('link');l.rel='stylesheet';l.href=h;l.setAttribute('data-g-font','');document.head.appendChild(l);}
else if(d.type==='granite:reload'){location.reload();}});
var t;window.addEventListener('scroll',function(){clearTimeout(t);t=setTimeout(function(){send({type:'granite:scrolled',y:window.scrollY})},80)},{passive:true});
})();</script>"""

# Runs before the page's own scripts, so the editor can explain a script the preview's isolation stopped.
PREVIEW_HEAD_SCRIPT = """<script>window.addEventListener('error',function(e){var m=String(e&&e.message||'');if(window.parent!==window&&/SecurityError|sandbox|insecure/i.test(m))parent.postMessage({type:'granite:blocked',message:m.slice(0,200)},'*')});</script>"""


class TablesProxy:
    """`tables.team` / `tables['team']` in templates -> list of row dicts."""

    def __init__(self, renderer):
        self._renderer = renderer

    def __getitem__(self, slug):
        rows = self._renderer.table_rows(slug)
        if rows is None:
            raise KeyError(slug)
        return rows

    def __contains__(self, slug):
        return self._renderer.table(slug) is not None


def split_suffix(url):
    """Separate the path from any ?query / #fragment."""
    match = re.search(r"[?#]", url)
    return (url, "") if not match else (url[:match.start()], url[match.start():])


def rewrite_urls(html, transform):
    """Apply ``transform(path)`` to every root-relative URL in HTML or CSS."""
    def fix(url):
        path, suffix = split_suffix(url)
        target = transform(path)
        if "?" in target and suffix.startswith("?"):
            suffix = "&" + suffix[1:]  # the transform added its own query string
        return target + suffix

    html = _URL_ATTR.sub(lambda m: f"{m.group(1)}{m.group(2)}{fix(m.group(3))}{m.group(2)}", html)
    return _CSS_URL.sub(lambda m: f"{m.group(1)}{m.group(2)}{fix(m.group(3))}{m.group(2)}{m.group(4)}", html)


def link_transform(style, current_path, base_url=""):
    """Build the URL transform for an exported file located at ``current_path``."""
    if style == "absolute" and base_url:
        base = base_url.rstrip("/")
        return lambda path: base + path
    if style == "relative":
        here = posixpath.dirname(current_path) or "/"

        def relative(path):
            target = path + "index.html" if path.endswith("/") else path
            return posixpath.relpath(target, here)
        return relative
    return None


class SiteRenderer:
    def __init__(self, preview=False, theme=None):
        self.preview = preview
        self.theme = theme or Theme.active()
        self.settings = all_settings()
        self.errors = []  # [(where, message)]
        self.now = utcnow()
        self.block_types = block_registry()
        self._tables = None
        self._rows = {}
        self._partials = None
        self._layouts = {}
        self._templates = {}
        self._css_version = None
        self._overrides = {}
        self._pages = None
        self.env = ImmutableSandboxedEnvironment(
            autoescape=True, loader=FunctionLoader(self._load_partial), auto_reload=True)
        self.env.filters["slugify"] = slugify
        self.env.filters["dateformat"] = _dateformat
        self.site = SimpleNamespace(
            name=self.settings.get("site_name", ""), tagline=self.settings.get("site_tagline", ""),
            base_url=(self.settings.get("base_url") or "").rstrip("/"),
            footer=footer_content(self.settings.get("footer"), self.now.year),
            header=header_content(self.settings.get("header")))
        for place in social.PLACES:
            getattr(self.site, place)["social"] = social.render(self.settings.get("social"), place)

    # ---- pages --------------------------------------------------------------
    def override(self, page_id, **fields):
        """Render a page with unsaved field values (editor live preview)."""
        self._overrides[page_id] = fields
        self._pages = None

    @property
    def pages(self):
        if self._pages is None:
            views = []
            for page in Page.query.order_by(Page.position, Page.id).all():
                if self.preview:
                    content = page.snapshot()
                elif page.published_data is not None:
                    content = page.published_data
                else:
                    continue
                data = {field: content.get(field) for field in CONTENT_FIELDS}
                data.update(self._overrides.get(page.id, {}))
                meta = data.get("meta") or {}
                views.append(SimpleNamespace(
                    id=page.id, slug=page.slug, path=page.path, url=page.path,
                    parent_id=page.parent_id, position=page.position,
                    show_in_nav=page.show_in_nav, nav_label=page.nav_label,
                    table_id=page.table_id, slug_column=page.slug_column,
                    is_collection=page.table_id is not None, is_home=page.path == "/",
                    is_published=page.published_data is not None,
                    updated_at=page.updated_at, published_at=page.published_at,
                    title=data.get("title") or "", mode=data.get("mode") or "blocks",
                    blocks=data.get("blocks") or [], source=data.get("source") or "",
                    css=data.get("css") or "", meta=meta, layout_id=data.get("layout_id"),
                    seo_title=meta.get("title") or data.get("title") or "",
                    description=meta.get("description") or ""))
            self._pages = views
        return self._pages

    def page(self, page_id):
        return next((p for p in self.pages if p.id == page_id), None)

    def routes(self):
        """Every output URL: [(path, page_view, row_or_None)]."""
        routes = []
        for view in self.pages:
            if not view.is_collection:
                routes.append((view.path, view, None))
                continue
            table = self.table(view.table_id)
            for row in (self.table_rows(table.slug) if table else []):
                routes.append((view.path.replace(ROW_TOKEN, self._row_slug(view, row)), view, row))
        return routes

    def resolve(self, path):
        if not path.endswith("/"):
            path += "/"
        return next(((view, row) for route, view, row in self.routes() if route == path), None)

    def nav(self, current_path):
        items, by_id = [], {}
        candidates = [p for p in self.pages if p.show_in_nav and not p.is_collection]
        for view in candidates:
            active = current_path == view.path or (view.path != "/" and current_path.startswith(view.path))
            by_id[view.id] = {"title": view.nav_label or view.title, "url": view.path, "id": view.id,
                              "active": active, "current": current_path == view.path, "children": []}
        home = next((p for p in candidates if p.path == "/"), None)
        for view in candidates:
            parent = by_id.get(view.parent_id)
            # Children of the home page sit beside it in the top-level menu.
            if parent is not None and not (home and view.parent_id == home.id):
                parent["children"].append(by_id[view.id])
            else:
                items.append(by_id[view.id])
        return items

    # ---- data tables --------------------------------------------------------
    def table(self, key):
        if self._tables is None:
            self._tables = DataTable.query.order_by(DataTable.name).all()
        if key in (None, ""):
            return None
        return next((t for t in self._tables if t.slug == key or t.id == key or str(t.id) == str(key)), None)

    def table_rows(self, slug):
        table = self.table(slug)
        if table is None:
            return None
        if table.slug not in self._rows:
            collection = next((p for p in self.pages if p.table_id == table.id), None)
            rows, seen = [], set()
            for record in table.rows:
                row = {c["key"]: (record.data or {}).get(c["key"]) for c in table.columns}
                for column in table.columns:  # formatted text is HTML: show it as such, not as code
                    if column["type"] == "richtext" and isinstance(row[column["key"]], str):
                        row[column["key"]] = Markup(row[column["key"]])
                row["_id"] = record.id
                base = slugify(row.get(collection.slug_column)) if collection and collection.slug_column else ""
                row_slug = base or f"row-{record.id}"
                if row_slug in seen:
                    row_slug = f"{row_slug}-{record.id}"
                seen.add(row_slug)
                row["_slug"] = row_slug
                row["_url"] = collection.path.replace(ROW_TOKEN, row_slug) if collection else ""
                rows.append(row)
            self._rows[table.slug] = rows
        return self._rows[table.slug]

    def _row_slug(self, view, row):
        return row["_slug"]

    # ---- theme --------------------------------------------------------------
    def _load_partial(self, name):
        if self._partials is None:
            self._partials = {}
            query = Partial.query.filter(db.or_(
                Partial.theme_id.is_(None), Partial.theme_id == (self.theme.id if self.theme else None)))
            for partial in sorted(query.all(), key=lambda p: p.theme_id is not None):
                self._partials[partial.name] = partial.source  # theme partial wins over global
        key = name[len("partials/"):] if name.startswith("partials/") else name
        if key not in self._partials:
            return None
        return self._partials[key], f"partial:{key}", lambda: True

    def layout_for(self, view):
        key = view.layout_id
        if key not in self._layouts:
            layout = db.session.get(Layout, key) if key else None
            if self.theme is not None and (layout is None or layout.theme_id != self.theme.id):
                same_name = layout and next((l for l in self.theme.layouts if l.name == layout.name), None)
                layout = same_name or self.theme.default_layout
            self._layouts[key] = layout
        return self._layouts[key]

    def theme_css(self):
        parts = []
        tokens = (self.theme.tokens if self.theme else None) or []
        declarations = "".join(
            f"  --{slugify(t.get('name'))}: {_css_value(t.get('value'))};\n"
            for t in tokens if t.get("name") and str(t.get("value", "")).strip())
        parts.append(f":root {{\n{declarations}}}\n")
        parts.append(CORE_CSS.strip() + "\n")
        theme_id = self.theme.id if self.theme else None
        sheets = Stylesheet.query.filter(
            Stylesheet.enabled.is_(True),
            db.or_(Stylesheet.theme_id.is_(None), Stylesheet.theme_id == theme_id),
        ).order_by(Stylesheet.position, Stylesheet.id).all()
        for sheet in sorted(sheets, key=lambda s: s.theme_id is not None):
            parts.append(f"\n/* ---- {sheet.name} ---- */\n{sheet.css.strip()}\n")
        footer = footer_content(get_setting("footer"))
        custom = []
        if footer["logo_height"] != 48:
            custom.append(f"--footer-logo-height: {footer['logo_height']}px;")
        if footer["logo_gap"] != 32:
            custom.append(f"--footer-logo-gap: {footer['logo_gap']}px;")
        if footer["logo_align"] != "left":
            custom.append(f"--footer-logo-align: {FOOTER_LOGO_ALIGN[footer['logo_align']][1]};")
        header = header_content(get_setting("header"))
        if header["logo_height"] != 36:
            custom.append(f"--header-logo-height: {header['logo_height']}px;")
        if custom:
            parts.append("\n:root { " + " ".join(custom) + " }\n")
        footer_css = FOOTER_MODES.get(get_setting("footer_mode"), FOOTER_MODES["normal"])[1]
        if footer_css:
            parts.append(f"\n/* ---- Footer placement (Settings) ---- */\n{footer_css}")
        return "".join(parts)

    # ---- rendering ----------------------------------------------------------
    def _template(self, source):
        if source not in self._templates:
            self._templates[source] = self.env.from_string(source)
        return self._templates[source]

    def _fail(self, where, exc):
        line = getattr(exc, "lineno", None)
        message = f"{type(exc).__name__}: {getattr(exc, 'message', None) or exc}"
        if line and isinstance(exc, TemplateSyntaxError):
            message += f" (line {line})"
        self.errors.append((where, message))
        if self.preview:
            return Markup(f'<div class="g-render-error"><strong>{escape(where)}</strong>\n{escape(message)}</div>')
        return Markup("")

    def render_string(self, source, ctx, where):
        if not source:
            return Markup("")
        try:
            return Markup(self._template(source).render(ctx))
        except Exception as exc:  # user-authored template: report, never crash
            return self._fail(where, exc)

    def _resolve(self, value, ctx, where):
        """Evaluate Jinja inside a text property, e.g. "{{ row.name }}"."""
        if isinstance(value, str) and _TEMPLATE_HINT.search(value):
            return self.render_string(value, ctx, where)
        return value

    def render_blocks(self, blocks, ctx):
        return Markup("").join(self.render_block(block, ctx) for block in blocks or [])

    def render_block(self, block, ctx):
        if block.get("hidden"):
            return Markup("")
        block_type = self.block_types.get(block.get("type"))
        where = f"{block_type.label if block_type else block.get('type')} block"
        if block_type is None:
            return self._fail(where, ValueError("unknown block type (was a component deleted?)"))
        raw = {f["key"] for f in block_type.fields if f.get("raw")}
        props = block_type.defaults()
        props.update(block.get("props") or {})
        props = {k: (v if k in raw else self._resolve(v, ctx, where)) for k, v in props.items()}
        child_list = [self.render_block(child, ctx) for child in block.get("children") or []] \
            if block_type.container else []
        attrs = Markup("")
        if props.get("anchor"):
            attrs += Markup(' id="{}"').format(slugify(props["anchor"]))
        if self.preview and block.get("id"):
            attrs += Markup(' data-block="{}"').format(block["id"])
        local = dict(ctx)
        if block_type.unpack_props:
            local.update(props)
        try:
            if block_type.prepare:
                local.update(block_type.prepare(props, self, ctx))
            local.update(props=props, attrs=attrs, child_list=child_list,
                         children=Markup("").join(child_list), block=block)
            return Markup(self._template(block_type.template).render(local))
        except Exception as exc:
            return self._fail(where, exc)

    def context(self, view, row=None, path=None):
        path = path or (view.path.replace(ROW_TOKEN, row["_slug"]) if row else view.path)
        ctx = {
            "site": self.site, "row": row, "nav": self.nav(path), "pages": self.pages,
            "tables": TablesProxy(self), "now": self.now, "preview": self.preview,
            "theme_css_url": THEME_CSS_PATH, "media_url": media_url,
            "url_for_page": self.url_for_page,
        }
        page = SimpleNamespace(**vars(view))
        page.url = path
        ctx["page"] = page
        where = f"Page “{view.title}”"
        page.title = self._resolve(view.title, ctx, where + " title")
        page.seo_title = self._resolve(view.seo_title, ctx, where + " SEO title")
        page.description = self._resolve(view.description, ctx, where + " description")
        return ctx

    def url_for_page(self, key):
        """Look up a page URL by id, slug or path."""
        for view in self.pages:
            if key in (view.id, view.slug, view.path) or str(key) == str(view.id):
                return view.path
        return ""

    def render_content(self, view, ctx):
        if view.mode == "code":
            return self.render_string(view.source, ctx, f"Page “{view.title}” source")
        return self.render_blocks(view.blocks, ctx)

    def theme_css_href(self):
        """Stylesheet address for exported pages. The ?v= value changes whenever the CSS does, so
        browsers that cached the old stylesheet fetch the new one instead of showing stale styles."""
        if self.preview:
            return THEME_CSS_PATH  # previews are served uncached
        if self._css_version is None:
            self._css_version = hashlib.sha1(self.theme_css().encode("utf-8")).hexdigest()[:10]
        return f"{THEME_CSS_PATH}?v={self._css_version}"

    def head_tags(self, view, ctx):
        page = ctx["page"]
        tags = []
        if page.description:
            tags.append(Markup('<meta name="description" content="{}">').format(page.description))
        if self.site.base_url:
            tags.append(Markup('<link rel="canonical" href="{}">').format(self.site.base_url + page.url))
        fonts_url = google_fonts_url(self.theme.tokens if self.theme else None)
        if fonts_url:
            tags.append(Markup('<link rel="preconnect" href="https://fonts.googleapis.com">\n'
                               '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
                               '<link rel="stylesheet" href="{}">').format(fonts_url))
        tags.append(Markup('<link rel="stylesheet" href="{}">').format(self.theme_css_href()))
        if view.css.strip():
            tags.append(Markup("<style>\n{}\n</style>").format(Markup(view.css.replace("</style", "<\\/style"))))
        extra = (view.meta or {}).get("head")
        if extra:
            tags.append(self.render_string(extra, ctx, f"Page “{view.title}” head code"))
        return Markup("\n  ").join(tags)

    def render_page(self, view, row=None, path=None):
        """Full HTML document with root-relative URLs."""
        ctx = self.context(view, row, path)
        ctx["content"] = self.render_content(view, ctx)
        ctx["head_tags"] = self.head_tags(view, ctx)
        layout = self.layout_for(view)
        name = f"Layout “{layout.name}”" if layout else "Built-in layout"
        html = str(self.render_string(layout.source if layout else BLANK_LAYOUT, ctx, name))
        if self.preview:
            if not html.strip():
                html = "<!doctype html><html><head>%s</head><body></body></html>" % ctx["head_tags"]
            banner = "".join(
                f'<div class="g-render-error"><strong>{escape(w)}</strong>\n{escape(m)}</div>'
                for w, m in self.errors if w.startswith("Layout") or w.startswith("Built-in"))
            html = _inject(_inject_head(html, PREVIEW_HEAD_SCRIPT), banner + PREVIEW_SCRIPT)
        return html

    def preview_url(self, path):
        """Where a site URL lives inside the admin preview."""
        prefix = preview_base()
        if path.startswith("/media/"):
            return prefix + path
        # Keep previewing the same theme when it is not the active one.
        pinned = self.theme is not None and not self.theme.is_active
        return prefix + path + (f"?theme={self.theme.id}" if pinned else "")

    def render_preview(self, view, row=None, path=None):
        html = self.render_page(view, row, path)
        return rewrite_urls(html, self.preview_url)


def header_content(stored):
    """The Header screen's saved value in the shape templates use (site.header)."""
    stored = stored if isinstance(stored, dict) else {}
    try:
        height = min(200, max(16, int(stored.get("logo_height") or 36)))
    except (TypeError, ValueError):
        height = 36
    return {"logo": str(stored.get("logo") or ""), "logo_height": height,
            "show_title": stored.get("show_title", True) is not False}


def footer_content(stored, year=None):
    """The Footer screen's saved value in the shape templates use (site.footer)."""
    stored = stored if isinstance(stored, dict) else {}
    lines = [line.strip() for line in str(stored.get("text") or "").splitlines() if line.strip()]
    if year is not None:
        lines = [line.replace("{year}", str(year)) for line in lines]
    def number(key, default, low, high):
        try:
            value = stored.get(key)
            return min(high, max(low, int(default if value in (None, "") else value)))
        except (TypeError, ValueError):
            return default

    height = number("logo_height", 48, 16, 200)
    align = stored.get("logo_align") if stored.get("logo_align") in FOOTER_LOGO_ALIGN else "left"
    return {
        "logos": [l for l in stored.get("logos") or [] if isinstance(l, dict) and l.get("image")],
        "links": [l for l in stored.get("links") or [] if isinstance(l, dict) and l.get("label") and l.get("url")],
        "text": lines, "logo_height": height,
        "logo_gap": number("logo_gap", 32, 0, 200), "logo_align": align,
    }


def media_url(value):
    """Accepts a stored filename or an already-built URL."""
    value = str(value or "")
    if not value or value.startswith(("/", "http://", "https://", "data:")):
        return value
    return f"/media/{value}"


def _inject_head(html, snippet):
    match = re.search(r"<head[^>]*>", html, re.I)
    return snippet + html if match is None else html[:match.end()] + snippet + html[match.end():]


def _inject(html, snippet):
    index = html.lower().rfind("</body>")
    return html + snippet if index < 0 else html[:index] + snippet + html[index:]


def _css_value(value):
    return re.sub(r"[;{}<>]", "", str(value)).strip()


DATE_STYLES = {"long": "{d} {B} {Y}", "short": "{d} {b} {Y}", "us": "{B} {d}, {Y}",
               "numeric": "{dd}/{mm}/{Y}", "iso": "{Y}-{mm}-{dd}"}


def _dateformat(value, fmt="%d %B %Y"):
    """Show a date. fmt is a named style (long, short, us, numeric, iso) or a strftime pattern."""
    from datetime import date, datetime
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    if not isinstance(value, (date, datetime)):
        return value
    if fmt in DATE_STYLES:
        return DATE_STYLES[fmt].format(d=value.day, dd=f"{value.day:02d}", mm=f"{value.month:02d}",
                                       B=value.strftime("%B"), b=value.strftime("%b"), Y=value.year)
    return value.strftime(fmt)