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


def test_card_image_shape(app):
    from granitecms.models import DataTable
    team = DataTable.query.filter_by(slug="team").one()
    team.columns = [*team.columns, {"key": "photo", "label": "Photo", "type": "media", "required": False, "options": []}]
    for row in team.rows:
        row.data = {**row.data, "photo": "face.jpg"}
    page = Page.query.filter_by(path="/team/").one()

    def cards(shape):
        page.blocks = [{"id": "d", "type": "datalist", "props": {
            "table": "team", "display": "cards", "columns": "photo,name", **({"image_shape": shape} if shape else {})}}]
        db.session.commit()
        html, renderer = render("/team/", preview=True)
        assert renderer.errors == []
        return re.search(r'<img class="(g-card-image[^"]*)"', html).group(1)

    assert cards(None) == "g-card-image"  # cards made before the setting existed stay wide
    assert cards("wide") == "g-card-image"
    assert cards("portrait") == "g-card-image g-card-image-portrait"
    assert cards("round") == "g-card-image g-card-image-round"


def _projects(app):
    from granitecms.models import DataRow, DataTable
    table = DataTable(name="Projects", slug="projects", columns=[
        {"key": "name", "label": "Name", "type": "text", "required": True, "options": []},
        {"key": "category", "label": "Category", "type": "select", "required": False, "options": ["Web", "Print", "Film"]},
        {"key": "images", "label": "Images", "type": "gallery", "required": False, "options": []},
    ])
    for index, (name, category, images) in enumerate([
            ("Atlas", "Web", ["atlas-1.jpg", "atlas-2.jpg"]), ("Birch", "Print", ["birch.jpg"]),
            ("Cedar", "Web", None)]):
        table.rows.append(DataRow(position=index, data={"name": name, "category": category, "images": images}))
    db.session.add(table)
    db.session.flush()
    listing = Page(title="Projects", slug="projects", position=9, parent=Page.query.filter_by(path="/").one(), blocks=[
        {"id": "d", "type": "datalist", "props": {"table": "projects", "display": "cards", "visitor_filter": "category"}}])
    detail = Page(title="{{ row.name }}", slug="project", parent=listing, table_id=table.id, slug_column="name",
                  show_in_nav=False, blocks=[{"id": "g", "type": "gallery", "props": {"column": "images"}}])
    for page in (listing, detail):
        page.path = page.compute_path()
        page.publish()
    db.session.add_all([listing, detail])
    db.session.commit()
    return listing, detail


def test_project_showcase_filter_buttons_and_gallery(app):
    listing, _ = _projects(app)
    html, renderer = render(listing.path)
    assert renderer.errors == []
    # buttons: All, then only the values that are in use, in the select column's order
    assert re.findall(r'data-g-filter="([^"]*)"', html) == ["", "Web", "Print"]
    assert re.findall(r'<div class="g-col" data-g-value="([^"]*)"', html) == ["Web", "Print", "Web"]
    assert html.count("gFilterReady") == 2  # one small script
    # the card image is the first image of the gallery; a row without images has none
    assert re.findall(r'class="g-card-image" src="([^"]+)"', html) == ["/media/atlas-1.jpg", "/media/birch.jpg"]

    html, renderer = render(listing.path + "atlas/")
    assert renderer.errors == []
    assert re.findall(r'<a class="g-gallery-item" href="([^"]+)"', html) == ["/media/atlas-1.jpg", "/media/atlas-2.jpg"]
    assert "data-g-lightbox" in html
    html, renderer = render(listing.path + "cedar/")
    assert renderer.errors == [] and "g-gallery" not in html  # nothing shown on the public page


def test_no_filter_buttons_without_a_choice(app):
    listing, _ = _projects(app)
    listing.blocks = [{"id": "d", "type": "datalist", "props": {
        "table": "projects", "display": "cards", "visitor_filter": "category", "filter_column": "category", "filter_value": "Print"}}]
    listing.publish()
    db.session.commit()
    html, _ = render(listing.path)
    assert "data-g-filter" not in html and "g-filterable" not in html


def test_formatted_text_column_renders_as_html(app):
    from granitecms.models import DataTable
    team = DataTable.query.filter_by(slug="team").one()
    team.columns = [*team.columns, {"key": "story", "label": "Story", "type": "richtext", "required": False, "options": []}]
    for row in team.rows:
        row.data = {**row.data, "story": '<h2>Background</h2><p>Joined <strong>early</strong>.</p><p><img src="/media/desk.png"></p>'}
    member = Page.query.filter_by(slug="member").one()
    member.blocks = [{"id": "r", "type": "richtext", "props": {"html": "<p>{{ row.story }}</p>"}}]
    member.publish()
    db.session.commit()
    html, renderer = render("/team/avery-stone/")
    assert renderer.errors == []
    # shown as formatting, not as code, and without a paragraph wrapped around the headings
    assert ('<div class="g-richtext "><h2>Background</h2><p>Joined <strong>early</strong>.</p>'
            '<p><img src="/media/desk.png"></p></div>') in html
    # too long for cards unless the column is asked for by name
    listing, _ = render("/team/")
    assert "Background" not in listing


def test_slideshow_display(app):
    listing, _ = _projects(app)
    listing.blocks = [{"id": "d", "type": "datalist", "props": {
        "table": "projects", "display": "slideshow", "columns": "name,category,images", "sort_by": "name",
        "sort_dir": "desc", "limit": 2, "slide_seconds": "4"}}]
    listing.publish()
    db.session.commit()
    html, renderer = render(listing.path)
    assert renderer.errors == []
    assert 'data-g-slides="4.0"' in html
    assert re.findall(r'<article class="(g-slide[^"]*)"', html) == ["g-slide is-active", "g-slide g-slide-with-image"]
    assert re.findall(r'<h3><a href="([^"]+)">([^<]+)</a></h3>', html) == [
        (listing.path + "cedar/", "Cedar"), (listing.path + "birch/", "Birch")]
    assert html.count('class="g-slides-dot') == 2 and html.count("Read more") == 2
    assert 'src="/media/birch.jpg"' in html

    listing.blocks[0]["props"]["limit"] = 1  # a single row needs no controls or script
    listing.blocks = [dict(listing.blocks[0], props={**listing.blocks[0]["props"], "limit": 1})]
    listing.publish()
    db.session.commit()
    html, _ = render(listing.path)
    assert "g-slides-nav" not in html and "currentScript" not in html


def _social_page(app, props, block="social"):
    """A published page holding one block. Can be called several times in a test."""
    listing = Page.query.filter_by(slug="projects").first() or _projects(app)[0]
    listing.blocks = [{"id": "s", "type": block, "props": props}]
    listing.publish()
    db.session.commit()
    html, renderer = render(listing.path)
    assert renderer.errors == []
    return html, listing


def test_social_links_block(app):
    html, _ = _social_page(app, {
        "facebook": "https://facebook.com/example", "instagram": "instagram.com/example",
        "x": "javascript:alert(1)", "youtube": "/local", "email": "info@example.org",
        "shape": "circle", "new_tab": True})
    assert re.findall(r'class="g-social-link g-social-(\w+)" href="([^"]+)"', html) == [
        ("facebook", "https://facebook.com/example"), ("instagram", "https://instagram.com/example"),
        ("email", "mailto:info@example.org")]
    assert "javascript:" not in html
    assert html.count('target="_blank"') == 2  # not the email link
    assert "g-social-circle" in html and html.count("<svg") == 3
    assert '<span class="g-social-name g-social-hidden">Facebook</span>' in html


def test_social_links_block_empty_shows_nothing_on_the_site(app):
    html, _ = _social_page(app, {})
    assert "g-social" not in html


def test_share_buttons_without_site_address_are_filled_in_by_the_browser(app):
    html, _ = _social_page(app, {"label": "Share", "x": False, "linkedin": False}, "share")
    assert re.findall(r'data-g-share="(\w+)"', html) == ["facebook", "email", "copy"]
    assert 'data-g-pattern="https://www.facebook.com/sharer/sharer.php?u=__URL__"' in html
    assert 'data-g-url="' not in html and "gShareReady" in html


def test_share_buttons_with_site_address_are_complete_links(app):
    from granitecms.models import set_setting
    set_setting("base_url", "https://www.example.org")
    html, listing = _social_page(app, {"facebook": False, "linkedin": False, "copy_link": False}, "share")
    address = "https%3A%2F%2Fwww.example.org" + listing.path.replace("/", "%2F")
    assert f'href="https://x.com/intent/post?url={address}&amp;text=' in html
    assert f'body={address}"' in html
    assert 'data-g-pattern="' not in html and "g-social-copy" not in html


def test_video_addresses():
    from granitecms.services.blocks import video_source
    for address in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ?si=abc",
                    "youtube.com/shorts/dQw4w9WgXcQ", "https://www.youtube.com/watch?feature=x&v=dQw4w9WgXcQ&t=42s",
                    "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"):
        assert video_source(address)["id"] == "dQw4w9WgXcQ", address
    assert video_source("https://youtu.be/dQw4w9WgXcQ?t=42")["embed"].endswith("&start=42")
    assert video_source("https://vimeo.com/123456789")["embed"] == "https://player.vimeo.com/video/123456789?autoplay=1&dnt=1"
    assert video_source("https://vimeo.com/123456789/abcdef1234")["embed"].endswith("&h=abcdef1234")
    assert video_source("https://example.org/video") is None and video_source("") is None


def test_video_block(app):
    html, _ = _social_page(app, {"url": "https://youtu.be/dQw4w9WgXcQ", "title": "Our <work>", "ratio": "4-3"}, "video")
    assert 'data-g-video="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1&amp;rel=0"' in html
    assert 'href="https://www.youtube.com/watch?v=dQw4w9WgXcQ"' in html and "aspect-ratio:4 / 3" in html
    assert "Play: Our &lt;work&gt;" in html and "Loads from YouTube" in html
    assert "<iframe" not in html and "ytimg" not in html  # nothing from YouTube until play is pressed
    html, _ = _social_page(app, {"url": "https://youtu.be/dQw4w9WgXcQ", "service_image": True}, "video")
    assert 'src="https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"' in html
    html, _ = _social_page(app, {"file": "clip.mp4", "poster": "birch.jpg"}, "video")
    assert '<video controls preload="metadata" src="/media/clip.mp4" poster="/media/birch.jpg"' in html
    assert "gVideoReady" not in html
    html, _ = _social_page(app, {"url": "https://example.org/nope"}, "video")
    assert "g-video" not in html


def test_accordion_block(app):
    listing, _ = _projects(app)
    listing.blocks = [{"id": "a", "type": "accordion", "props": {"style": "boxes"}, "children": [
        {"id": "a1", "type": "accordion_item", "props": {"title": "Is it free?", "html": "<p>Yes.</p>", "open": True}},
        {"id": "a2", "type": "accordion_item", "props": {"title": "Who runs it?", "html": "<p>We do.</p>"}}]},
        {"id": "b", "type": "accordion", "props": {"table": "projects", "question_column": "name", "answer_column": "category"}}]
    listing.publish()
    db.session.commit()
    html, renderer = render(listing.path)
    assert renderer.errors == []
    assert '<details class="g-accordion-item " open><summary>Is it free?</summary><div class="g-accordion-body g-richtext"><p>Yes.</p></div></details>' in html
    assert html.count("<details") == 5  # two by hand, three rows of the table
    assert '<summary>Birch</summary><div class="g-accordion-body g-richtext"><p>Print</p></div>' in html
    assert "g-accordion-boxes" in html and "<summary>Atlas</summary>" in html


def test_call_to_action_block(app):
    html, _ = _social_page(app, {"title": "Join us", "text": "It is easy.", "button_label": "Sign up", "button_url": "/join/",
                                 "button2_label": "No link", "style": "dark", "layout": "split"}, "cta")
    assert 'class="g-cta g-cta-dark g-cta-split "' in html and "<h2>Join us</h2>" in html
    assert '<a class="g-button g-cta-main" href="/join/">Sign up</a>' in html and "No link" not in html


def test_dates_in_lists_are_written_out(app):
    from granitecms.services.renderer import _dateformat
    assert _dateformat("2026-12-05", "long") == "5 December 2026"
    assert _dateformat("2026-12-05", "short") == "5 Dec 2026"
    assert _dateformat("2026-12-05", "us") == "December 5, 2026"
    assert _dateformat("2026-12-05", "numeric") == "05/12/2026"
    assert _dateformat("2026-12-05", "iso") == "2026-12-05"
    assert _dateformat("2026-12-05") == "05 December 2026" and _dateformat("soon", "long") == "soon"
    from granitecms.models import DataRow, DataTable
    table = DataTable(name="News", slug="news", columns=[
        {"key": "title", "label": "Title", "type": "text"}, {"key": "date", "label": "Date", "type": "date"}])
    db.session.add(table)
    db.session.flush()
    db.session.add(DataRow(table_id=table.id, position=0, data={"title": "Launch", "date": "2026-12-05"}))
    db.session.commit()
    html, _ = _social_page(app, {"table": "news", "display": "table"}, "datalist")
    assert "<td>5 December 2026</td>" in html
    html, _ = _social_page(app, {"table": "news", "display": "table", "date_format": "iso"}, "datalist")
    assert "<td>2026-12-05</td>" in html
