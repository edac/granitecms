"""Block type registry.

A block instance stored on a page looks like::

    {"id": "b_k3x9", "type": "heading", "props": {...}, "children": [...]}

Each block type declares the fields that drive the inspector form and a Jinja
template rendered in the sandbox. Templates receive ``props``, ``attrs`` (id and
editor hooks for the root element), ``children`` (rendered child HTML) and
``child_list`` (one entry per child), plus the normal page context.
"""
import re
from dataclasses import dataclass, field
from urllib.parse import quote

from ..models import Component
from . import social
from .tables_io import gallery_list

FIELD_TYPES = [
    ("text", "Text"), ("textarea", "Multi-line text"), ("richtext", "Rich text"),
    ("code", "Code"), ("number", "Number"), ("boolean", "Toggle"),
    ("select", "Select"), ("color", "Colour"), ("media", "Media"), ("medialist", "Image list"),
    ("url", "Link"), ("table", "Data table"), ("partial", "Partial"),
]

ADVANCED_FIELDS = [
    {"key": "css_class", "label": "CSS class", "type": "text", "group": "Advanced"},
    {"key": "anchor", "label": "Anchor ID", "type": "text", "group": "Advanced",
     "help": "Sets the element id so links can jump to it."},
]


@dataclass
class BlockType:
    type: str
    label: str
    template: str
    fields: list = field(default_factory=list)
    icon: str = "square"
    category: str = "Content"
    container: bool = False
    description: str = ""
    prepare: object = None  # callable(props, renderer, ctx) -> extra template context
    unpack_props: bool = False  # expose each prop as a top-level template variable
    summary_key: str = ""  # prop shown beside the block in the outline

    def defaults(self):
        return {f["key"]: f.get("default", False if f["type"] == "boolean" else "")
                for f in self.all_fields()}

    def all_fields(self):
        return list(self.fields) + ADVANCED_FIELDS

    def to_dict(self):
        return {"type": self.type, "label": self.label, "icon": self.icon,
                "category": self.category, "container": self.container,
                "description": self.description, "fields": self.all_fields(),
                "defaults": self.defaults(), "summary_key": self.summary_key}


def _opts(*pairs):
    return [{"value": v, "label": l} for v, l in pairs]


ALIGN = _opts(("left", "Left"), ("center", "Centre"), ("right", "Right"))
PADDING = _opts(("none", "None"), ("s", "Small"), ("m", "Medium"), ("l", "Large"), ("xl", "Extra large"))


def _prepare_datalist(props, renderer, ctx):
    table = renderer.table(props.get("table"))
    if table is None:
        return {"rows": [], "columns": [], "items": [], "missing": True}
    rows = list(renderer.table_rows(table.slug))
    fcol, fval = props.get("filter_column"), str(props.get("filter_value") or "")
    if fcol and fval != "":
        rows = [r for r in rows if str(r.get(fcol, "")).strip().lower() == fval.strip().lower()]
    sort = props.get("sort_by")
    if sort:
        rows.sort(key=lambda r: (r.get(sort) is None, _sort_key(r.get(sort))),
                  reverse=props.get("sort_dir") == "desc")
    try:
        limit = int(props.get("limit") or 0)
    except (TypeError, ValueError):
        limit = 0
    if limit > 0:
        rows = rows[:limit]
    wanted = [k.strip() for k in str(props.get("columns") or "").split(",") if k.strip()]
    # Formatted text is long: it is shown in a list only when its column is asked for by name.
    columns = [c for c in table.columns if (c["key"] in wanted if wanted else c["type"] != "richtext")]
    if wanted:
        columns.sort(key=lambda c: wanted.index(c["key"]))
    items = []
    if props.get("display") == "custom":
        for index, row in enumerate(rows):
            items.append(renderer.render_string(
                props.get("template") or "", dict(ctx, row=row, index=index), "Data list template"))
    image_col = next((c["key"] for c in columns if c["type"] == "media"), None)
    gallery_cols = [c["key"] for c in columns if c["type"] == "gallery"]
    text_cols = [c for c in columns if c["key"] != image_col and c["type"] != "gallery"]

    def card_image(row):
        """The image column's file, or failing that the first image of a gallery column."""
        if image_col and row.get(image_col):
            return row[image_col]
        for key in gallery_cols:
            images = gallery_list(row.get(key))
            if images:
                return images[0]
        return ""

    # Buttons that let visitors narrow the list to one value of a column.
    filter_col, filter_values = str(props.get("visitor_filter") or "").strip(), []
    column = next((c for c in table.columns if c["key"] == filter_col), None)
    if column is not None and column["type"] != "gallery" and props.get("display") not in ("custom", "slideshow"):
        present = {str(r.get(filter_col)) for r in rows if r.get(filter_col) not in (None, "")}
        filter_values = [o for o in column.get("options") or [] if o in present]
        filter_values += sorted(present - set(filter_values), key=str.lower)
    if len(filter_values) < 2:
        filter_col, filter_values = "", []
    return {"rows": rows, "columns": columns, "items": items, "missing": False,
            "image_col": image_col, "card_image": card_image,
            "title_col": text_cols[0] if text_cols else None, "detail_cols": text_cols[1:],
            "filter_col": filter_col, "filter_values": filter_values}


_BLOCK_TAG = r"(?:p|h[1-6]|ul|ol|blockquote|pre|div|figure|table)"
_P_BEFORE_BLOCK = re.compile(rf"<p>\s*(?=<{_BLOCK_TAG}\b)", re.I)
_P_AFTER_BLOCK = re.compile(rf"(</{_BLOCK_TAG}>)\s*</p>", re.I)


def _prepare_richtext(props, renderer, ctx):
    """A paragraph holding only "{{ row.description }}" would wrap that column's own
    paragraphs and headings in a second <p>; drop the outer one."""
    text = str(props.get("html") or "")
    return {"rich": _P_AFTER_BLOCK.sub(r"\1", _P_BEFORE_BLOCK.sub("", text))}


def _prepare_gallery(props, renderer, ctx):
    images = []
    column, row = str(props.get("column") or "").strip(), ctx.get("row")
    if column and row:
        images = gallery_list(row.get(column) if hasattr(row, "get") else None)
    return {"images": images or gallery_list(props.get("images"))}


def _prepare_social(props, renderer, ctx):
    return {"links": social.links(props)}


_YOUTUBE = re.compile(r"(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?(?:[^#\s]*&)?v=|embed/|shorts/|live/|v/))([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", re.I)
_VIMEO = re.compile(r"vimeo\.com/(?:video/|channels/[^/\s]+/|groups/[^/\s]+/videos/)?(\d{5,12})(?:/([0-9a-f]{6,16}))?", re.I)
_START = re.compile(r"[?&#](?:t|start)=(\d+)s?(?:$|[&#])", re.I)
RATIOS = {"16-9": "16 / 9", "4-3": "4 / 3", "1-1": "1 / 1", "9-16": "9 / 16"}


def video_source(address):
    """What a pasted video address points to: the player to load and a page to fall back on."""
    address = str(address or "").strip()
    start = _START.search(address)
    found = _YOUTUBE.search(address)
    if found:
        vid = found.group(1)
        extra = f"&start={start.group(1)}" if start else ""
        return {"service": "YouTube", "id": vid,
                "embed": f"https://www.youtube-nocookie.com/embed/{vid}?autoplay=1&rel=0{extra}",
                "watch": f"https://www.youtube.com/watch?v={vid}",
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"}
    found = _VIMEO.search(address)
    if found:
        vid, key = found.group(1), found.group(2)
        return {"service": "Vimeo", "id": vid,
                "embed": f"https://player.vimeo.com/video/{vid}?autoplay=1&dnt=1" + (f"&h={key}" if key else ""),
                "watch": f"https://vimeo.com/{vid}" + (f"/{key}" if key else ""), "thumbnail": ""}
    return None


def _prepare_video(props, renderer, ctx):
    address = str(props.get("url") or "").strip()
    source = video_source(address)
    poster = str(props.get("poster") or "")
    media_url = ctx["media_url"]
    if source and not poster and props.get("service_image") and source["thumbnail"]:
        poster_url = source["thumbnail"]
    else:
        poster_url = media_url(poster) if poster else ""
    return {"source": source, "poster_url": poster_url, "unknown": bool(address) and source is None,
            "ratio": RATIOS.get(props.get("ratio"), RATIOS["16-9"])}


def _prepare_accordion(props, renderer, ctx):
    """Questions and answers taken from a data table, when one is chosen."""
    table = renderer.table(props.get("table")) if props.get("table") else None
    if table is None:
        return {"items": [], "missing": bool(props.get("table"))}
    by_key = {c["key"]: c for c in table.columns}
    question = str(props.get("question_column") or "").strip()
    answer = str(props.get("answer_column") or "").strip()
    texts = [c["key"] for c in table.columns if c["type"] in ("text", "longtext", "richtext")]
    question = question if question in by_key else (texts[0] if texts else "")
    answer = answer if answer in by_key else next((k for k in texts if k != question), "")
    items = []
    for row in renderer.table_rows(table.slug):
        title, body = row.get(question), row.get(answer)
        if title in (None, "") or body in (None, ""):
            continue
        rich = by_key[answer]["type"] == "richtext"
        items.append({"title": title, "html": body if rich else None,
                      "lines": [] if rich else [line for line in str(body).splitlines() if line.strip()]})
    return {"items": items, "missing": False}


# Where each network accepts a link to share. URL and TITLE are filled in.
SHARE_TARGETS = [
    ("facebook", "Facebook", "https://www.facebook.com/sharer/sharer.php?u=__URL__"),
    ("x", "X", "https://x.com/intent/post?url=__URL__&text=__TITLE__"),
    ("linkedin", "LinkedIn", "https://www.linkedin.com/sharing/share-offsite/?url=__URL__"),
    ("bluesky", "Bluesky", "https://bsky.app/intent/compose?text=__TITLE__%20__URL__"),
    ("threads", "Threads", "https://www.threads.net/intent/post?text=__TITLE__%20__URL__"),
    ("whatsapp", "WhatsApp", "https://wa.me/?text=__TITLE__%20__URL__"),
    ("email", "Email", "mailto:?subject=__TITLE__&body=__URL__"),
]
SHARE_DEFAULT = ("facebook", "x", "linkedin", "email")


def _prepare_share(props, renderer, ctx):
    page, base = ctx.get("page"), (getattr(ctx.get("site"), "base_url", "") or "").rstrip("/")
    # With a site address in Settings the links are complete in the HTML; without
    # one the visitor's browser fills in the address of the page it is showing.
    url = base + page.url if base and page is not None else ""
    title = str(getattr(page, "seo_title", "") or getattr(page, "title", "") or "")
    links = []
    for key, label, pattern in SHARE_TARGETS:
        if not props.get(key):
            continue
        href = pattern.replace("__URL__", quote(url, safe="")).replace("__TITLE__", quote(title, safe="")) if url else "#"
        links.append({"key": key, "label": label, "url": href, "pattern": pattern, "icon": social.icon(key),
                      "external": key != "email",
                      "title": "Share by email" if key == "email" else "Share on " + label})
    return {"links": links, "share_url": url, "copy_icon": social.icon("link")}


def _sort_key(value):
    if isinstance(value, bool):
        return (0, int(value), "")
    if isinstance(value, (int, float)):
        return (0, value, "")
    return (1, 0, str(value).lower())


_CELL = """{% macro cell(row, c) -%}
{%- set v = row[c.key] -%}
{%- if v is none or v == '' -%}
{%- elif c.type == 'boolean' -%}{{ 'Yes' if v else 'No' }}
{%- elif c.type == 'url' -%}<a href="{{ v }}">{{ v }}</a>
{%- elif c.type == 'email' -%}<a href="mailto:{{ v }}">{{ v }}</a>
{%- elif c.type == 'date' -%}{{ v|dateformat(props.date_format or 'long') }}
{%- elif c.type == 'media' -%}<img src="{{ media_url(v) }}" alt="" loading="lazy">
{%- elif c.type == 'gallery' -%}{% for image in v %}<img src="{{ media_url(image) }}" alt="" loading="lazy"> {% endfor %}
{%- else -%}{{ v }}{%- endif -%}
{%- endmacro %}
{% macro filterbar() -%}
<div class="g-filter" role="group" aria-label="Filter"><button type="button" class="g-filter-button is-active" data-g-filter="" aria-pressed="true">All</button>{% for value in filter_values %}<button type="button" class="g-filter-button" data-g-filter="{{ value }}" aria-pressed="false">{{ value }}</button>{% endfor %}</div>
{%- endmacro %}
{% macro fval(row) -%}{% if filter_col %} data-g-value="{{ row[filter_col] if row[filter_col] is not none else '' }}"{% endif %}{%- endmacro %}"""

_FILTER_JS = """<script>(function(){if(window.gFilterReady)return;window.gFilterReady=1;document.addEventListener('click',function(e){var b=e.target.closest('[data-g-filter]');if(!b)return;var box=b.closest('.g-filterable');if(!box)return;var v=b.getAttribute('data-g-filter');box.querySelectorAll('[data-g-filter]').forEach(function(x){var on=x===b;x.classList.toggle('is-active',on);x.setAttribute('aria-pressed',on?'true':'false');});box.querySelectorAll('[data-g-value]').forEach(function(c){c.hidden=v!==''&&c.getAttribute('data-g-value')!==v;});});})();</script>"""
_SLIDES_JS = """<script>(function(box){var s=box.querySelectorAll('.g-slide'),d=box.querySelectorAll('.g-slides-dot'),i=0,t,ms=1000*parseFloat(box.getAttribute('data-g-slides')||0);if(s.length<2)return;function go(n){s[i].classList.remove('is-active');if(d[i])d[i].classList.remove('is-active');i=(n+s.length)%s.length;s[i].classList.add('is-active');if(d[i])d[i].classList.add('is-active');}function stop(){clearInterval(t);}function play(){stop();if(ms>0&&!(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches))t=setInterval(function(){go(i+1);},ms);}box.addEventListener('click',function(e){var b=e.target.closest('[data-g-slide]');if(!b)return;var v=b.getAttribute('data-g-slide');go(v==='prev'?i-1:v==='next'?i+1:parseInt(v,10));play();});box.addEventListener('mouseenter',stop);box.addEventListener('mouseleave',play);box.addEventListener('focusin',stop);box.addEventListener('focusout',play);play();})(document.currentScript.parentNode);</script>"""
_SHARE_JS = """<script>(function(){if(window.gShareReady)return;window.gShareReady=1;document.addEventListener('click',function(e){var a=e.target.closest('[data-g-share]');if(!a)return;var u=a.getAttribute('data-g-url')||location.href.split('#')[0];if(a.getAttribute('data-g-share')==='copy'){e.preventDefault();var n=a.querySelector('.g-social-name'),was=n.textContent,done=function(){n.textContent='Link copied';a.classList.add('is-done');setTimeout(function(){n.textContent=was;a.classList.remove('is-done');},2000);};if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(u).then(done,function(){window.prompt('Copy this link',u);});else window.prompt('Copy this link',u);return;}var p=a.getAttribute('data-g-pattern');if(p)a.href=p.replace('__URL__',encodeURIComponent(u)).replace('__TITLE__',encodeURIComponent(document.title));});})();</script>"""
_SOCIAL_CLASSES = """g-social g-social-{{ props.shape or 'plain' }} g-social-{{ props.size or 'm' }} g-social-color-{{ props.color or 'text' }}{% if props.align %} g-align-{{ props.align }}{% endif %} {{ props.css_class }}"""
_SOCIAL_NAME = """<span class="g-social-name{% if not props.names %} g-social-hidden{% endif %}">"""
_VIDEO_JS = """<script>(function(){if(window.gVideoReady)return;window.gVideoReady=1;document.addEventListener('click',function(e){var a=e.target.closest('[data-g-video]');if(!a||e.ctrlKey||e.metaKey||e.shiftKey)return;e.preventDefault();var f=document.createElement('iframe');f.src=a.getAttribute('data-g-video');f.title=a.getAttribute('data-g-title')||'Video';f.allow='autoplay; fullscreen; picture-in-picture; encrypted-media';f.allowFullscreen=true;f.setAttribute('referrerpolicy','strict-origin-when-cross-origin');a.parentNode.replaceChild(f,a);f.focus();});})();</script>"""
_LIGHTBOX_JS = """<script>(function(){if(window.gLightboxReady)return;window.gLightboxReady=1;var d,img,list=[],at=0;function show(i){at=(i+list.length)%list.length;img.src=list[at].href;}function build(){d=document.createElement('dialog');d.className='g-lightbox';d.innerHTML='<button type="button" class="g-lightbox-prev" aria-label="Previous image">&#8249;</button><img alt=""><button type="button" class="g-lightbox-next" aria-label="Next image">&#8250;</button><button type="button" class="g-lightbox-close" aria-label="Close">&#215;</button>';img=d.querySelector('img');document.body.appendChild(d);d.addEventListener('click',function(e){var c=e.target.className||'';if(c==='g-lightbox-prev')show(at-1);else if(c==='g-lightbox-next')show(at+1);else if(e.target!==img)d.close();});d.addEventListener('keydown',function(e){if(e.key==='ArrowLeft')show(at-1);if(e.key==='ArrowRight')show(at+1);});}document.addEventListener('click',function(e){var a=e.target.closest('[data-g-lightbox] a');if(!a||!window.HTMLDialogElement||e.ctrlKey||e.metaKey||e.shiftKey)return;e.preventDefault();if(!d)build();list=Array.prototype.slice.call(a.closest('[data-g-lightbox]').querySelectorAll('a'));d.classList.toggle('g-lightbox-single',list.length<2);show(list.indexOf(a));d.showModal();});})();</script>"""

BUILTIN = [
    # ---- layout -------------------------------------------------------------
    BlockType(
        "section", "Section", category="Layout", icon="section", container=True,
        description="Full-width band with background, padding and a centred container.",
        fields=[
            {"key": "width", "label": "Content width", "type": "select", "default": "normal",
             "options": _opts(("narrow", "Narrow"), ("normal", "Normal"), ("wide", "Wide"), ("full", "Full"))},
            {"key": "padding", "label": "Vertical padding", "type": "select", "default": "l", "options": PADDING},
            {"key": "align", "label": "Text align", "type": "select", "default": "left", "options": ALIGN},
            {"key": "background", "label": "Background", "type": "color"},
            {"key": "text_color", "label": "Text colour", "type": "color"},
            {"key": "background_image", "label": "Background image", "type": "media"},
        ],
        template="""<section{{ attrs }} class="g-section g-pad-{{ props.padding }} {{ props.css_class }}" style="{% if props.background %}background-color:{{ props.background }};{% endif %}{% if props.background_image %}background-image:url('{{ media_url(props.background_image) }}');background-size:cover;background-position:center;{% endif %}{% if props.text_color %}color:{{ props.text_color }};{% endif %}"><div class="g-container g-w-{{ props.width }} g-align-{{ props.align }}">{{ children }}</div></section>""",
    ),
    BlockType(
        "columns", "Columns", category="Layout", icon="columns", container=True,
        description="Responsive grid. Each child block becomes one cell.",
        fields=[
            {"key": "columns", "label": "Columns", "type": "select", "default": "2",
             "options": _opts(("2", "2"), ("3", "3"), ("4", "4"), ("1-2", "1/3 + 2/3"), ("2-1", "2/3 + 1/3"))},
            {"key": "gap", "label": "Gap", "type": "select", "default": "m",
             "options": _opts(("s", "Small"), ("m", "Medium"), ("l", "Large"))},
            {"key": "valign", "label": "Vertical align", "type": "select", "default": "start",
             "options": _opts(("start", "Top"), ("center", "Middle"), ("end", "Bottom"), ("stretch", "Stretch"))},
        ],
        template="""<div{{ attrs }} class="g-columns g-cols-{{ props.columns }} g-gap-{{ props.gap }} g-valign-{{ props.valign }} {{ props.css_class }}">{% for child in child_list %}<div class="g-col">{{ child }}</div>{% endfor %}</div>""",
    ),
    BlockType(
        "group", "Group", category="Layout", icon="group", container=True,
        description="Stacks several blocks together, e.g. inside one column.",
        fields=[
            {"key": "style", "label": "Style", "type": "select", "default": "plain",
             "options": _opts(("plain", "Plain"), ("card", "Card"), ("outline", "Outline"))},
            {"key": "padding", "label": "Padding", "type": "select", "default": "none", "options": PADDING},
            {"key": "background", "label": "Background", "type": "color"},
            {"key": "align", "label": "Text align", "type": "select", "default": "left", "options": ALIGN},
        ],
        template="""<div{{ attrs }} class="g-group g-group-{{ props.style }} g-box-{{ props.padding }} g-align-{{ props.align }} {{ props.css_class }}"{% if props.background %} style="background-color:{{ props.background }}"{% endif %}>{{ children }}</div>""",
    ),
    BlockType(
        "divider", "Divider / spacer", category="Layout", icon="divider",
        fields=[
            {"key": "style", "label": "Style", "type": "select", "default": "line",
             "options": _opts(("line", "Line"), ("space", "Empty space"))},
            {"key": "size", "label": "Size", "type": "select", "default": "m",
             "options": _opts(("s", "Small"), ("m", "Medium"), ("l", "Large"))},
        ],
        template="""<hr{{ attrs }} class="g-divider g-divider-{{ props.style }} g-divider-{{ props.size }} {{ props.css_class }}">""",
    ),
    # ---- content ------------------------------------------------------------
    BlockType(
        "heading", "Heading", icon="heading", summary_key="text",
        fields=[
            {"key": "text", "label": "Text", "type": "text", "default": "Heading"},
            {"key": "level", "label": "Level", "type": "select", "default": "h2",
             "options": _opts(*[(f"h{i}", f"H{i}") for i in range(1, 7)])},
            {"key": "align", "label": "Align", "type": "select", "default": "", "options": [{"value": "", "label": "Inherit"}] + ALIGN},
        ],
        template="""<{{ props.level or 'h2' }}{{ attrs }} class="g-heading {% if props.align %}g-align-{{ props.align }}{% endif %} {{ props.css_class }}">{{ props.text }}</{{ props.level or 'h2' }}>""",
    ),
    BlockType(
        "richtext", "Rich text", icon="text", summary_key="html", prepare=_prepare_richtext,
        fields=[{"key": "html", "label": "Content", "type": "richtext", "default": "<p>Write something…</p>"}],
        template="""<div{{ attrs }} class="g-richtext {{ props.css_class }}">{{ rich|safe }}</div>""",
    ),
    BlockType(
        "image", "Image", icon="image", summary_key="alt",
        fields=[
            {"key": "src", "label": "Image", "type": "media"},
            {"key": "alt", "label": "Alt text", "type": "text"},
            {"key": "caption", "label": "Caption", "type": "text"},
            {"key": "link", "label": "Link", "type": "url"},
            {"key": "size", "label": "Size", "type": "select", "default": "full",
             "options": _opts(("full", "Full width"), ("auto", "Natural size"), ("small", "Small"), ("medium", "Medium"))},
            {"key": "align", "label": "Align", "type": "select", "default": "center", "options": ALIGN},
            {"key": "rounded", "label": "Rounded corners", "type": "boolean", "default": True},
        ],
        template="""<figure{{ attrs }} class="g-image g-image-{{ props.size }} g-align-{{ props.align }} {% if props.rounded %}g-rounded{% endif %} {{ props.css_class }}">{% if props.link %}<a href="{{ props.link }}">{% endif %}{% if props.src %}<img src="{{ media_url(props.src) }}" alt="{{ props.alt }}" loading="lazy">{% else %}<div class="g-placeholder">Choose an image</div>{% endif %}{% if props.link %}</a>{% endif %}{% if props.caption %}<figcaption>{{ props.caption }}</figcaption>{% endif %}</figure>""",
    ),
    BlockType(
        "button", "Button", icon="button", summary_key="label",
        fields=[
            {"key": "label", "label": "Label", "type": "text", "default": "Learn more"},
            {"key": "url", "label": "Link", "type": "url", "default": "/"},
            {"key": "style", "label": "Style", "type": "select", "default": "primary",
             "options": _opts(("primary", "Primary"), ("secondary", "Secondary"), ("outline", "Outline"), ("link", "Text link"))},
            {"key": "align", "label": "Align", "type": "select", "default": "", "options": [{"value": "", "label": "Inherit"}] + ALIGN},
            {"key": "new_tab", "label": "Open in new tab", "type": "boolean"},
        ],
        template="""<p{{ attrs }} class="g-button-wrap {% if props.align %}g-align-{{ props.align }}{% endif %} {{ props.css_class }}"><a class="g-button g-button-{{ props.style }}" href="{{ props.url }}"{% if props.new_tab %} target="_blank" rel="noopener"{% endif %}>{{ props.label }}</a></p>""",
    ),
    BlockType(
        "gallery", "Gallery", icon="image", summary_key="column", prepare=_prepare_gallery,
        description="Grid of images that open large when clicked.",
        fields=[
            {"key": "images", "label": "Images", "type": "medialist"},
            {"key": "column", "label": "Or take the images from a column", "type": "text",
             "help": "On a page bound to a data table: the key of an Image gallery column, for example "
                     "images. Each row's page then shows that row's images."},
            {"key": "per_row", "label": "Images per row", "type": "select", "default": "3",
             "options": _opts(("2", "2"), ("3", "3"), ("4", "4"))},
            {"key": "shape", "label": "Image shape", "type": "select", "default": "wide",
             "options": _opts(("wide", "Wide"), ("square", "Square"), ("full", "Whole image, not cropped"))},
            {"key": "lightbox", "label": "Open images large when clicked", "type": "boolean", "default": True},
        ],
        template="""{% if images %}<div{{ attrs }} class="g-gallery g-gallery-{{ props.per_row }} g-gallery-{{ props.shape }} {{ props.css_class }}"{% if props.lightbox %} data-g-lightbox{% endif %}>{% for image in images %}<a class="g-gallery-item" href="{{ media_url(image) }}"><img src="{{ media_url(image) }}" alt="" loading="lazy"></a>{% endfor %}{% if props.lightbox %}""" + _LIGHTBOX_JS + """{% endif %}</div>{% elif preview %}<div{{ attrs }} class="g-placeholder">Add images to the gallery</div>{% endif %}""",
    ),
    BlockType(
        "social", "Social links", icon="link", category="Social", prepare=_prepare_social,
        description="Icons that link to your organisation's social media profiles.",
        fields=[
            *[{"key": key, "label": label, "type": "text", "placeholder": "https://…"}
              for key, label in social.NETWORKS],
            {"key": "email", "label": "Email", "type": "text", "help": "An email address, for example info@example.org."},
            {"key": "names", "label": "Show names beside the icons", "type": "boolean"},
            {"key": "shape", "label": "Icon style", "type": "select", "default": "plain",
             "options": _opts(("plain", "Icon only"), ("circle", "In a circle"), ("square", "In a rounded square"))},
            {"key": "color", "label": "Colour", "type": "select", "default": "text",
             "options": _opts(("text", "Text colour"), ("primary", "Theme primary colour"), ("muted", "Muted"))},
            {"key": "size", "label": "Size", "type": "select", "default": "m",
             "options": _opts(("s", "Small"), ("m", "Medium"), ("l", "Large"))},
            {"key": "align", "label": "Align", "type": "select", "default": "", "options": [{"value": "", "label": "Inherit"}] + ALIGN},
            {"key": "new_tab", "label": "Open in a new tab", "type": "boolean", "default": True},
        ],
        template="""{% if links %}<ul{{ attrs }} class='""" + _SOCIAL_CLASSES + """'>{% for l in links %}<li><a class="g-social-link g-social-{{ l.key }}" href="{{ l.url }}"{% if props.new_tab and l.external %} target="_blank"{% endif %}{% if l.external %} rel="noopener noreferrer me"{% endif %}>{{ l.icon }}""" + _SOCIAL_NAME + """{{ l.label }}</span></a></li>{% endfor %}</ul>{% elif preview %}<div{{ attrs }} class="g-placeholder">Add the address of at least one profile</div>{% endif %}""",
    ),
    BlockType(
        "share", "Share buttons", icon="external", category="Social", summary_key="label", prepare=_prepare_share,
        description="Buttons that let visitors share the page they are reading.",
        fields=[
            {"key": "label", "label": "Label", "type": "text", "default": "Share"},
            *[{"key": key, "label": label, "type": "boolean", "default": key in SHARE_DEFAULT}
              for key, label, _ in SHARE_TARGETS],
            {"key": "copy_link", "label": "Copy link", "type": "boolean", "default": True},
            {"key": "names", "label": "Show names beside the icons", "type": "boolean"},
            {"key": "shape", "label": "Icon style", "type": "select", "default": "plain",
             "options": _opts(("plain", "Icon only"), ("circle", "In a circle"), ("square", "In a rounded square"))},
            {"key": "color", "label": "Colour", "type": "select", "default": "text",
             "options": _opts(("text", "Text colour"), ("primary", "Theme primary colour"), ("muted", "Muted"))},
            {"key": "size", "label": "Size", "type": "select", "default": "m",
             "options": _opts(("s", "Small"), ("m", "Medium"), ("l", "Large"))},
            {"key": "align", "label": "Align", "type": "select", "default": "", "options": [{"value": "", "label": "Inherit"}] + ALIGN},
        ],
        template="""{% if links or props.copy_link %}<div{{ attrs }} class="g-share{% if props.align %} g-align-{{ props.align }}{% endif %} {{ props.css_class }}">{% if props.label %}<span class="g-share-label">{{ props.label }}</span>{% endif %}<ul class='""" + _SOCIAL_CLASSES.replace("{% if props.align %} g-align-{{ props.align }}{% endif %} {{ props.css_class }}", "") + """'>{% for l in links %}<li><a class="g-social-link g-social-{{ l.key }}" href="{{ l.url }}" data-g-share="{{ l.key }}"{% if share_url %} data-g-url="{{ share_url }}"{% else %} data-g-pattern="{{ l.pattern }}"{% endif %}{% if l.external %} target="_blank" rel="noopener noreferrer"{% endif %} title="{{ l.title }}">{{ l.icon }}""" + _SOCIAL_NAME + """{% if props.names %}{{ l.label }}{% else %}{{ l.title }}{% endif %}</span></a></li>{% endfor %}{% if props.copy_link %}<li><button type="button" class="g-social-link g-social-copy" data-g-share="copy"{% if share_url %} data-g-url="{{ share_url }}"{% endif %} title="Copy link">{{ copy_icon }}""" + _SOCIAL_NAME + """Copy link</span></button></li>{% endif %}</ul>""" + _SHARE_JS + """</div>{% endif %}""",
    ),
    BlockType(
        "video", "Video", icon="monitor", summary_key="title", prepare=_prepare_video,
        description="A YouTube or Vimeo video, or a video file from the media library.",
        fields=[
            {"key": "url", "label": "YouTube or Vimeo address", "type": "text", "placeholder": "https://www.youtube.com/watch?v=…",
             "help": "Paste the address of the video's page. Nothing is loaded from YouTube or Vimeo until the visitor presses play."},
            {"key": "file", "label": "Or a video file", "type": "media", "accept": "video",
             "help": "An MP4 or WebM file from the media library. Used when no address is given."},
            {"key": "title", "label": "Title", "type": "text",
             "help": "Says what the video is. Shown on the play button and read out by screen readers."},
            {"key": "poster", "label": "Preview image", "type": "media",
             "help": "Shown before the video plays. Without one the video area is dark."},
            {"key": "service_image", "label": "Use YouTube's own preview image", "type": "boolean",
             "help": "Only when no preview image is chosen. The image comes from YouTube, so YouTube is contacted when the page opens."},
            {"key": "ratio", "label": "Shape", "type": "select", "default": "16-9",
             "options": _opts(("16-9", "Widescreen (16:9)"), ("4-3", "Standard (4:3)"), ("1-1", "Square"), ("9-16", "Upright (9:16)"))},
            {"key": "size", "label": "Size", "type": "select", "default": "full",
             "options": _opts(("full", "Full width"), ("medium", "Medium"), ("small", "Small"))},
            {"key": "caption", "label": "Caption", "type": "text"},
        ],
        template="""{% if source or props.file %}<figure{{ attrs }} class="g-video g-video-{{ props.size or 'full' }} {{ props.css_class }}"><div class="g-video-frame" style="aspect-ratio:{{ ratio }}">{% if source %}<a class="g-video-play" href="{{ source.watch }}" target="_blank" rel="noopener noreferrer" data-g-video="{{ source.embed }}" data-g-title="{{ props.title or 'Video' }}">{% if poster_url %}<img src="{{ poster_url }}" alt="" loading="lazy">{% endif %}<span class="g-video-button" aria-hidden="true"></span><span class="g-video-label">Play{% if props.title %}: {{ props.title }}{% else %} video{% endif %}<small>Loads from {{ source.service }}</small></span></a>{% else %}<video controls preload="metadata" src="{{ media_url(props.file) }}"{% if poster_url %} poster="{{ poster_url }}"{% endif %}{% if props.title %} aria-label="{{ props.title }}"{% endif %}></video>{% endif %}</div>{% if props.caption %}<figcaption>{{ props.caption }}</figcaption>{% endif %}{% if source %}""" + _VIDEO_JS + """{% endif %}</figure>{% elif preview %}<div{{ attrs }} class="g-placeholder">{% if unknown %}This is not a YouTube or Vimeo video address{% else %}Paste a video address or choose a video file{% endif %}</div>{% endif %}""",
    ),
    BlockType(
        "accordion", "Accordion / FAQ", icon="group", container=True, prepare=_prepare_accordion,
        description="Questions that open to show their answers. Put Accordion items inside, or fill it from a data table.",
        fields=[
            {"key": "table", "label": "Fill from a data table", "type": "table",
             "help": "Optional. Each row becomes one question. Leave empty to add Accordion items by hand."},
            {"key": "question_column", "label": "Column with the questions", "type": "text",
             "help": "The column's key, for example question. Blank uses the first text column."},
            {"key": "answer_column", "label": "Column with the answers", "type": "text",
             "help": "The column's key, for example answer. Blank uses the next text column."},
            {"key": "style", "label": "Style", "type": "select", "default": "lines",
             "options": _opts(("lines", "Lines between questions"), ("boxes", "Each question in a box"))},
        ],
        template="""{% if items or child_list %}<div{{ attrs }} class="g-accordion g-accordion-{{ props.style or 'lines' }} {{ props.css_class }}">{{ children }}{% for item in items %}<details class="g-accordion-item"><summary>{{ item.title }}</summary><div class="g-accordion-body g-richtext">{% if item.html is not none %}{{ item.html }}{% else %}{% for line in item.lines %}<p>{{ line }}</p>{% endfor %}{% endif %}</div></details>{% endfor %}</div>{% elif preview %}<div{{ attrs }} class="g-placeholder">{% if missing %}Choose a data table that exists{% else %}Add Accordion items inside this block{% endif %}</div>{% endif %}""",
    ),
    BlockType(
        "accordion_item", "Accordion item", icon="chevron-down", summary_key="title", prepare=_prepare_richtext,
        description="One question and its answer. Place it inside an Accordion / FAQ block.",
        fields=[
            {"key": "title", "label": "Question or heading", "type": "text", "default": "A question"},
            {"key": "html", "label": "Answer", "type": "richtext", "default": "<p>The answer.</p>"},
            {"key": "open", "label": "Open when the page loads", "type": "boolean"},
        ],
        template="""<details{{ attrs }} class="g-accordion-item {{ props.css_class }}"{% if props.open %} open{% endif %}><summary>{{ props.title }}</summary><div class="g-accordion-body g-richtext">{{ rich|safe }}</div></details>""",
    ),
    BlockType(
        "cta", "Call to action", icon="rocket", summary_key="title",
        description="A coloured panel with a heading, a line of text and one or two buttons.",
        fields=[
            {"key": "title", "label": "Heading", "type": "text", "default": "Ready to get started?"},
            {"key": "text", "label": "Text", "type": "textarea", "default": "Tell visitors what to do next."},
            {"key": "button_label", "label": "Button label", "type": "text", "default": "Contact us"},
            {"key": "button_url", "label": "Button link", "type": "url", "default": "/"},
            {"key": "button2_label", "label": "Second button label", "type": "text"},
            {"key": "button2_url", "label": "Second button link", "type": "url"},
            {"key": "style", "label": "Colour", "type": "select", "default": "primary",
             "options": _opts(("primary", "Theme primary colour"), ("dark", "Dark"), ("light", "Light"), ("outline", "Outline only"))},
            {"key": "layout", "label": "Layout", "type": "select", "default": "center",
             "options": _opts(("center", "Centred"), ("split", "Text left, buttons right"))},
        ],
        template="""<div{{ attrs }} class="g-cta g-cta-{{ props.style or 'primary' }} g-cta-{{ props.layout or 'center' }} {{ props.css_class }}"><div class="g-cta-text">{% if props.title %}<h2>{{ props.title }}</h2>{% endif %}{% if props.text %}<p>{{ props.text }}</p>{% endif %}</div>{% if (props.button_label and props.button_url) or (props.button2_label and props.button2_url) %}<p class="g-cta-buttons">{% if props.button_label and props.button_url %}<a class="g-button g-cta-main" href="{{ props.button_url }}">{{ props.button_label }}</a>{% endif %}{% if props.button2_label and props.button2_url %}<a class="g-button g-button-outline" href="{{ props.button2_url }}">{{ props.button2_label }}</a>{% endif %}</p>{% endif %}</div>""",
    ),
    BlockType(
        "hero", "Hero", icon="hero", summary_key="title",
        description="Large introduction with headline, text, buttons and optional image.",
        fields=[
            {"key": "eyebrow", "label": "Eyebrow", "type": "text"},
            {"key": "title", "label": "Headline", "type": "text", "default": "A clear, confident headline"},
            {"key": "subtitle", "label": "Supporting text", "type": "textarea",
             "default": "One or two sentences that explain what this page is about."},
            {"key": "button_label", "label": "Button label", "type": "text", "default": "Get started"},
            {"key": "button_url", "label": "Button link", "type": "url", "default": "/"},
            {"key": "button2_label", "label": "Second button label", "type": "text"},
            {"key": "button2_url", "label": "Second button link", "type": "url"},
            {"key": "image", "label": "Image", "type": "media"},
            {"key": "align", "label": "Align", "type": "select", "default": "left",
             "options": _opts(("left", "Left"), ("center", "Centre"))},
            {"key": "background", "label": "Background", "type": "color"},
            {"key": "background_image", "label": "Background image", "type": "media",
             "help": "Fills the whole hero, behind the text."},
            {"key": "overlay", "label": "Darken background image", "type": "select", "default": "medium",
             "options": _opts(("none", "No"), ("light", "A little"), ("medium", "Medium"), ("strong", "Strongly")),
             "help": "Darkens the image and turns the text white so it stays readable."},
            {"key": "text_color", "label": "Text colour", "type": "color"},
        ],
        template="""{% set shade = {"light": "0.25", "medium": "0.45", "strong": "0.65"}.get(props.overlay) if props.background_image else none %}<section{{ attrs }} class="g-hero g-hero-{{ props.align }} {% if props.image %}g-hero-with-image{% endif %} {% if props.background_image %}g-hero-bg-image{% endif %} {% if shade %}g-hero-dark{% endif %} {{ props.css_class }}" style="{% if props.background %}background-color:{{ props.background }};{% endif %}{% if props.background_image %}background-image:{% if shade %}linear-gradient(rgba(0,0,0,{{ shade }}),rgba(0,0,0,{{ shade }})),{% endif %}url('{{ media_url(props.background_image) }}');{% endif %}{% if props.text_color %}color:{{ props.text_color }};{% endif %}"><div class="g-container g-hero-inner"><div class="g-hero-copy">{% if props.eyebrow %}<p class="g-eyebrow">{{ props.eyebrow }}</p>{% endif %}<h1>{{ props.title }}</h1>{% if props.subtitle %}<p class="g-lead">{{ props.subtitle }}</p>{% endif %}{% if props.button_label or props.button2_label %}<p class="g-hero-actions">{% if props.button_label %}<a class="g-button g-button-primary" href="{{ props.button_url }}">{{ props.button_label }}</a>{% endif %}{% if props.button2_label %}<a class="g-button g-button-outline" href="{{ props.button2_url }}">{{ props.button2_label }}</a>{% endif %}</p>{% endif %}</div>{% if props.image %}<div class="g-hero-media"><img src="{{ media_url(props.image) }}" alt=""></div>{% endif %}</div></section>""",
    ),
    BlockType(
        "card", "Card", icon="card", summary_key="title",
        description="Image, title, text and link. Place several inside Columns.",
        fields=[
            {"key": "image", "label": "Image", "type": "media"},
            {"key": "title", "label": "Title", "type": "text", "default": "Card title"},
            {"key": "text", "label": "Text", "type": "textarea", "default": "A short description."},
            {"key": "link_label", "label": "Link label", "type": "text"},
            {"key": "link_url", "label": "Link", "type": "url"},
        ],
        template="""<article{{ attrs }} class="g-card {{ props.css_class }}">{% if props.image %}<img class="g-card-image" src="{{ media_url(props.image) }}" alt="" loading="lazy">{% endif %}<div class="g-card-body">{% if props.title %}<h3>{{ props.title }}</h3>{% endif %}{% if props.text %}<p>{{ props.text }}</p>{% endif %}{% if props.link_label %}<p><a class="g-card-link" href="{{ props.link_url }}">{{ props.link_label }} →</a></p>{% endif %}</div></article>""",
    ),
    BlockType(
        "quote", "Quote", icon="quote", summary_key="text",
        fields=[
            {"key": "text", "label": "Quote", "type": "textarea", "default": "Something worth repeating."},
            {"key": "cite", "label": "Attribution", "type": "text"},
        ],
        template="""<blockquote{{ attrs }} class="g-quote {{ props.css_class }}"><p>{{ props.text }}</p>{% if props.cite %}<footer>— {{ props.cite }}</footer>{% endif %}</blockquote>""",
    ),
    # ---- dynamic ------------------------------------------------------------
    BlockType(
        "datalist", "Data list", category="Dynamic", icon="table", summary_key="table",
        description="Show rows from a data table as a table, cards, or your own template.",
        prepare=_prepare_datalist,
        fields=[
            {"key": "table", "label": "Data table", "type": "table"},
            {"key": "display", "label": "Display as", "type": "select", "default": "table",
             "options": _opts(("table", "Table"), ("cards", "Cards"), ("list", "List"),
                              ("slideshow", "Slideshow"), ("custom", "Custom template"))},
            {"key": "columns", "label": "Columns", "type": "text",
             "help": "Comma-separated column keys in display order. Blank shows all."},
            {"key": "per_row", "label": "Cards per row", "type": "select", "default": "3",
             "options": _opts(("2", "2"), ("3", "3"), ("4", "4"))},
            {"key": "image_shape", "label": "Card image shape", "type": "select", "default": "wide",
             "options": _opts(("wide", "Wide"), ("square", "Square"), ("portrait", "Portrait (for people)"),
                              ("round", "Round (for people)"), ("full", "Whole image, not cropped")),
             "help": "How the image at the top of each card is cropped."},
            {"key": "slide_seconds", "label": "Slideshow: seconds per slide", "type": "number", "default": 6,
             "help": "How long each row shows before the next one. 0 stops it moving on its own."},
            {"key": "link_rows", "label": "Link to row pages", "type": "boolean", "default": True,
             "help": "Applies when a collection page is bound to this table."},
            {"key": "sort_by", "label": "Sort by column", "type": "text"},
            {"key": "sort_dir", "label": "Sort direction", "type": "select", "default": "asc",
             "options": _opts(("asc", "Ascending"), ("desc", "Descending"))},
            {"key": "filter_column", "label": "Filter column", "type": "text"},
            {"key": "filter_value", "label": "Filter value", "type": "text"},
            {"key": "limit", "label": "Limit", "type": "number", "help": "0 or blank shows every row."},
            {"key": "date_format", "label": "Show dates as", "type": "select", "default": "long",
             "options": _opts(("long", "15 December 2026"), ("short", "15 Dec 2026"), ("us", "December 15, 2026"),
                              ("numeric", "15/12/2026"), ("iso", "2026-12-15"))},
            {"key": "visitor_filter", "label": "Filter buttons for visitors", "type": "text",
             "help": "A column key, for example category. Visitors get a button for each value "
                     "and can narrow the list to it. Blank shows no buttons."},
            {"key": "template", "label": "Row template", "type": "code", "mode": "jinja2", "raw": True,
             "default": "<p><strong>{{ row.name }}</strong></p>",
             "help": "Used when display is Custom. Rendered once per row with `row` and `index`."},
        ],
        template=_CELL + """{% if missing %}{% if preview %}<div{{ attrs }} class="g-placeholder">Choose a data table</div>{% endif %}
{% elif props.display == 'custom' %}<div{{ attrs }} class="g-datalist {{ props.css_class }}">{% for item in items %}{{ item }}{% endfor %}</div>
{% elif props.display == 'cards' %}{% if filter_col %}<div{{ attrs }} class="g-filterable {{ props.css_class }}">{{ filterbar() }}<div class="g-columns g-cols-{{ props.per_row }} g-gap-m g-valign-stretch">{% else %}<div{{ attrs }} class="g-columns g-cols-{{ props.per_row }} g-gap-m g-valign-stretch {{ props.css_class }}">{% endif %}{% for row in rows %}<div class="g-col"{{ fval(row) }}><article class="g-card">{% set image = card_image(row) %}{% if image %}<img class="g-card-image{% if props.image_shape in ('square', 'portrait', 'round', 'full') %} g-card-image-{{ props.image_shape }}{% endif %}" src="{{ media_url(image) }}" alt="" loading="lazy">{% endif %}<div class="g-card-body">{% if title_col %}<h3>{% if props.link_rows and row._url %}<a href="{{ row._url }}">{{ row[title_col.key] }}</a>{% else %}{{ row[title_col.key] }}{% endif %}</h3>{% endif %}{% for c in detail_cols %}{% if row[c.key] is not none and row[c.key] != '' %}<p><span class="g-label">{{ c.label }}</span> {{ cell(row, c) }}</p>{% endif %}{% endfor %}</div></article></div>{% endfor %}</div>{% if filter_col %}""" + _FILTER_JS + """</div>{% endif %}
{% elif props.display == 'slideshow' %}<div{{ attrs }} class="g-slides {{ props.css_class }}" data-g-slides="{{ props.slide_seconds|float(6) }}" role="group" aria-roledescription="carousel">{% for row in rows %}{% set image = card_image(row) %}<article class="g-slide{% if image %} g-slide-with-image{% endif %}{% if loop.first %} is-active{% endif %}" aria-label="{{ loop.index }} of {{ loop.length }}">{% if image %}<img class="g-slide-image" src="{{ media_url(image) }}" alt=""{% if not loop.first %} loading="lazy"{% endif %}>{% endif %}<div class="g-slide-body">{% if title_col %}<h3>{% if props.link_rows and row._url %}<a href="{{ row._url }}">{{ row[title_col.key] }}</a>{% else %}{{ row[title_col.key] }}{% endif %}</h3>{% endif %}{% for c in detail_cols %}{% if row[c.key] is not none and row[c.key] != '' %}<div class="g-slide-text">{{ cell(row, c) }}</div>{% endif %}{% endfor %}{% if props.link_rows and row._url %}<p><a class="g-card-link" href="{{ row._url }}">Read more</a></p>{% endif %}</div></article>{% endfor %}{% if rows|length > 1 %}<div class="g-slides-nav"><button type="button" class="g-slides-arrow" data-g-slide="prev" aria-label="Previous">&#8249;</button>{% for row in rows %}<button type="button" class="g-slides-dot{% if loop.first %} is-active{% endif %}" data-g-slide="{{ loop.index0 }}" aria-label="Show {{ loop.index }} of {{ loop.length }}"></button>{% endfor %}<button type="button" class="g-slides-arrow" data-g-slide="next" aria-label="Next">&#8250;</button></div>""" + _SLIDES_JS + """{% endif %}</div>
{% elif props.display == 'list' %}{% if filter_col %}<div{{ attrs }} class="g-filterable {{ props.css_class }}">{{ filterbar() }}<ul class="g-list">{% else %}<ul{{ attrs }} class="g-list {{ props.css_class }}">{% endif %}{% for row in rows %}<li{{ fval(row) }}>{% if title_col %}{% if props.link_rows and row._url %}<a href="{{ row._url }}">{{ row[title_col.key] }}</a>{% else %}<strong>{{ row[title_col.key] }}</strong>{% endif %}{% endif %}{% for c in detail_cols %}{% if row[c.key] is not none and row[c.key] != '' %} <span class="g-list-meta">{{ cell(row, c) }}</span>{% endif %}{% endfor %}</li>{% endfor %}</ul>{% if filter_col %}""" + _FILTER_JS + """</div>{% endif %}
{% else %}{% if filter_col %}<div{{ attrs }} class="g-filterable {{ props.css_class }}">{{ filterbar() }}<div class="g-table-wrap">{% else %}<div{{ attrs }} class="g-table-wrap {{ props.css_class }}">{% endif %}<table class="g-table"><thead><tr>{% for c in columns %}<th>{{ c.label }}</th>{% endfor %}</tr></thead><tbody>{% for row in rows %}<tr{{ fval(row) }}>{% for c in columns %}<td>{% if loop.first and props.link_rows and row._url %}<a href="{{ row._url }}">{{ cell(row, c) }}</a>{% else %}{{ cell(row, c) }}{% endif %}</td>{% endfor %}</tr>{% endfor %}</tbody></table></div>{% if filter_col %}""" + _FILTER_JS + """</div>{% endif %}{% endif %}""",
    ),
    BlockType(
        "nav", "Navigation", category="Dynamic", icon="nav",
        description="Menu built from pages marked “show in navigation”.",
        fields=[
            {"key": "style", "label": "Style", "type": "select", "default": "horizontal",
             "options": _opts(("horizontal", "Horizontal"), ("vertical", "Vertical"))},
            {"key": "children", "label": "Include child pages", "type": "boolean"},
        ],
        template="""<nav{{ attrs }} class="g-nav g-nav-{{ props.style }} {{ props.css_class }}"><ul>{% for item in nav %}<li{% if item.active %} class="is-active"{% endif %}><a href="{{ item.url }}">{{ item.title }}</a>{% if props.children and item.children %}<ul>{% for sub in item.children %}<li{% if sub.active %} class="is-active"{% endif %}><a href="{{ sub.url }}">{{ sub.title }}</a></li>{% endfor %}</ul>{% endif %}</li>{% endfor %}</ul></nav>""",
    ),
    BlockType(
        "partial", "Partial", category="Dynamic", icon="partial", summary_key="name",
        description="Include a reusable partial from the theme.",
        fields=[{"key": "name", "label": "Partial", "type": "partial"}],
        template="""{% if props.name %}{% include props.name %}{% elif preview %}<div class="g-placeholder">Choose a partial</div>{% endif %}""",
    ),
    BlockType(
        "html", "HTML / Jinja", category="Dynamic", icon="code",
        description="Raw HTML. Jinja expressions such as {{ row.name }} are evaluated.",
        fields=[{"key": "html", "label": "Code", "type": "code", "mode": "jinja2",
                 "default": "<div>\n  <!-- your HTML -->\n</div>"}],
        template="""{{ props.html|safe }}""",
    ),
]

BUILTIN_TYPES = {b.type: b for b in BUILTIN}


def component_block(component):
    return BlockType(
        type=component.block_type, label=component.name, template=component.template,
        fields=[dict(f) for f in (component.fields or [])], icon="component",
        category="Components", container=bool(component.is_container),
        description=component.description, unpack_props=True,
        summary_key=(component.fields[0]["key"] if component.fields else ""),
    )


def block_registry():
    """Built-in block types plus every user-defined component."""
    registry = dict(BUILTIN_TYPES)
    for component in Component.query.order_by(Component.name).all():
        block = component_block(component)
        registry[block.type] = block
    return registry


def walk(blocks):
    for block in blocks or []:
        yield block
        yield from walk(block.get("children"))
