import re
from granitecms.extensions import db
from granitecms.models import Layout, Page, Partial, Theme
from granitecms.services.renderer import SiteRenderer, link_transform, rewrite_urls


def render(path, preview=False):
    renderer = SiteRenderer(preview=preview)
    view, row = renderer.resolve(path)
    return renderer.render_page(view, row, path), renderer


def test_home_renders_blocks_inside_layout(app):
    html, renderer = render("/")
    assert renderer.errors == []
    assert "<!doctype html>" in html
    assert "Build pages without waiting on a deploy" in html
    assert re.search(r'<link rel="stylesheet" href="/assets/theme\.css\?v=[0-9a-f]{10}">', html)
    assert 'class="site-header"' in html  # partial include
    assert "data-block" not in html  # editor hooks only in preview


def test_preview_adds_editor_hooks_and_prefix(app):
    renderer = SiteRenderer(preview=True)
    view, row = renderer.resolve("/")
    html = renderer.render_preview(view, row)
    assert "data-block=" in html
    assert 'href="/preview/site/assets/theme.css"' in html
    assert 'href="/preview/site/team/"' in html


def test_collection_pages_one_per_row(app):
    renderer = SiteRenderer()
    paths = [path for path, _, _ in renderer.routes()]
    assert "/team/avery-stone/" in paths and "/team/sam-okafor/" in paths
    assert not any("{row}" in p for p in paths)
    html, renderer = render("/team/avery-stone/")
    assert renderer.errors == []
    assert "<title>Avery Stone" in html
    assert "Head of Engineering" in html
    assert 'content="Head of Engineering at My Site"' in html
    assert "mailto:avery@example.com" in html


def test_datalist_links_rows_to_collection_page(app):
    html, _ = render("/team/")
    assert 'href="/team/jordan-reyes/"' in html
    assert html.index("Avery Stone") < html.index("Jordan Reyes") < html.index("Sam Okafor")


def test_text_props_are_escaped_and_row_values_not_double_escaped(app):
    page = Page.query.filter_by(path="/about/").one()
    page.blocks = [{"id": "x", "type": "heading", "props": {"text": "Fish & <chips>"}}]
    page.publish()
    db.session.commit()
    html, _ = render("/about/")
    assert "Fish &amp; &lt;chips&gt;" in html
    from granitecms.models import DataRow
    row = DataRow.query.first()
    row.data = dict(row.data, role="R&D <lead>")
    db.session.commit()
    html, _ = render("/team/avery-stone/")
    assert "R&amp;D &lt;lead&gt;" in html and "&amp;amp;" not in html


def test_sandbox_blocks_unsafe_template_access(app):
    page = Page.query.filter_by(path="/about/").one()
    page.mode, page.source = "code", "{{ ''.__class__.__mro__[1].__subclasses__() }}"
    page.publish()
    db.session.commit()
    html, renderer = render("/about/")
    assert renderer.errors and "SecurityError" in renderer.errors[0][1]
    assert "subprocess" not in html


def test_template_errors_are_reported_not_raised(app):
    page = Page.query.filter_by(path="/about/").one()
    page.mode, page.source = "code", "{% if %}"
    db.session.commit()
    renderer = SiteRenderer(preview=True)
    view, row = renderer.resolve("/about/")
    html = renderer.render_preview(view, row)
    assert "g-render-error" in html
    assert "line 1" in renderer.errors[0][1]


def test_code_mode_has_tables_and_row_helpers(app):
    page = Page.query.filter_by(path="/about/").one()
    page.mode = "code"
    page.source = "{% for p in tables.team %}<a href=\"{{ p._url }}\">{{ p.name }}</a>{% endfor %}"
    page.publish()
    db.session.commit()
    html, renderer = render("/about/")
    assert renderer.errors == []
    assert '<a href="/team/sam-okafor/">Sam Okafor</a>' in html


def test_drafts_and_unpublished_changes_are_not_exported(app):
    page = Page.query.filter_by(path="/about/").one()
    page.title = "About (working copy)"
    db.session.commit()
    assert page.status == "changed"
    html, _ = render("/about/")
    assert "working copy" not in html
    preview_html, _ = render("/about/", preview=True)
    assert "working copy" in preview_html
    page.unpublish()
    db.session.commit()
    assert SiteRenderer().resolve("/about/") is None
    assert all(item["url"] != "/about/" for item in SiteRenderer().nav("/"))


def test_theme_css_has_tokens_core_and_stylesheets(app):
    css = SiteRenderer().theme_css()
    assert "--color-primary: #1f4fd8;" in css
    assert ".g-container" in css and ".site-header" in css
    assert css.index(".g-container") < css.index(".site-header")


def test_layout_falls_back_when_theme_changes(app):
    from granitecms.services.seed import create_default_theme
    other = create_default_theme("Other", "other", active=False)
    other.layouts[0].source = "<html><body>OTHER {{ content }}</body></html>"
    Theme.query.update({Theme.is_active: False})
    other.is_active = True
    db.session.commit()
    html, _ = render("/")
    assert "OTHER" in html


def test_partial_theme_overrides_global(app):
    db.session.add(Partial(theme_id=None, name="header", source="GLOBAL-HEADER"))
    db.session.add(Partial(theme_id=None, name="notice", source="GLOBAL-NOTICE"))
    layout = Layout.query.filter_by(is_default=True).first()
    layout.source = layout.source.replace("<main>", '{% include "notice" %}<main>')
    db.session.commit()
    html, _ = render("/")
    assert "GLOBAL-NOTICE" in html and "GLOBAL-HEADER" not in html


def test_rewrite_urls_relative_and_absolute():
    html = '<a href="/team/?x=1#top">t</a><img src="/media/a.png"><a href="//cdn.x/y">c</a><a href="https://x.y/">e</a>'
    relative = rewrite_urls(html, link_transform("relative", "/team/avery/index.html"))
    assert 'href="../index.html?x=1#top"' in relative
    assert 'src="../../media/a.png"' in relative
    assert 'href="//cdn.x/y"' in relative and 'href="https://x.y/"' in relative
    absolute = rewrite_urls(html, link_transform("absolute", "/index.html", "https://example.com/"))
    assert 'href="https://example.com/team/?x=1#top"' in absolute
    assert link_transform("root", "/index.html") is None
    css = rewrite_urls("a{background:url('/media/bg.png')}", link_transform("relative", "/assets/theme.css"))
    assert "url('../media/bg.png')" in css


def test_seeded_pages_start_fully_published(app):
    assert {p.status for p in Page.query.all()} == {"published"}


def test_google_fonts_used_by_the_theme_are_loaded(app):
    from granitecms.models import Theme
    from granitecms.services.fonts import google_fonts_url, stack_for
    assert google_fonts_url([{"name": "font-body", "type": "font", "value": "Georgia, serif"}]) == ""
    assert "<link rel=\"preconnect\"" not in render("/")[0]
    theme = Theme.active()
    tokens = [dict(t) for t in theme.tokens]
    for token in tokens:
        if token["name"] == "font-body":
            token["value"] = stack_for("open sans")
        if token["name"] == "font-heading":
            token["value"] = '"Lobster", cursive'
        if token["name"] == "heading-weight":
            token["value"] = "800"
    theme.tokens = tokens
    db.session.commit()
    assert stack_for("open sans").startswith("'Open Sans', system-ui")
    html, renderer = render("/")
    assert renderer.errors == []
    # Lobster only has 400; Open Sans gets the usual weights plus the 800 the heading token asks for.
    assert ('href="https://fonts.googleapis.com/css2?family=Lobster&amp;family=Open+Sans:ital,wght@'
            '0,400;0,500;0,600;0,700;0,800;1,400;1,500;1,600;1,700;1,800&amp;display=swap"') in html
    assert html.index("fonts.googleapis.com/css2") < html.index("/assets/theme.css")


def _hero(app, **props):
    home = Page.query.filter_by(path="/").one()
    blocks = [dict(b) for b in home.blocks]
    hero = next(b for b in blocks if b["type"] == "hero")
    hero["props"] = {**hero["props"], **props}
    home.blocks = blocks
    db.session.commit()
    html, renderer = render("/", preview=True)
    assert renderer.errors == []
    return re.search(r"<section[^>]*g-hero[^>]*>", html).group(0)


def test_hero_background_image(app):
    plain = _hero(app)
    assert "background-image" not in plain and "g-hero-dark" not in plain and "g-hero-bg-image" not in plain

    tag = _hero(app, background_image="/media/hills.jpg")  # an older block without the darken setting
    assert "g-hero-bg-image" in tag and "g-hero-dark" in tag
    assert "linear-gradient(rgba(0,0,0,0.45),rgba(0,0,0,0.45)),url(" in tag and "hills.jpg" in tag

    tag = _hero(app, background_image="/media/hills.jpg", overlay="none", text_color="#102030")
    assert "linear-gradient" not in tag and "g-hero-dark" not in tag
    assert "hills.jpg" in tag and "color:#102030" in tag
