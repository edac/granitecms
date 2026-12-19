"""Every admin screen renders, and role rules hold."""
import io
import re
import os

import pytest
from flask.testing import FlaskClient

from granitecms.extensions import db
from granitecms.models import (Component, DataRow, DataTable, ExportJob, Layout, Media, Page, Partial,
                               Stylesheet, Theme, User)

GET_PATHS = [
    "/", "/pages/", "/pages/1", "/data/", "/data/1", "/media-library/", "/media-library/list.json",
    "/themes/", "/themes/1", "/themes/1?tab=layouts", "/themes/1?tab=partials", "/themes/1?tab=stylesheets",
    "/themes/1?tab=settings", "/themes/assets/layout/1", "/themes/assets/partial/1",
    "/themes/assets/stylesheet/1", "/themes/1/export.json", "/components/", "/components/1", "/export/",
    "/account", "/search.json?q=team", "/preview/site/", "/preview/site/team/avery-stone/",
    "/preview/site/assets/theme.css", "/preview/site/data/team.json", "/data/1/export.csv", "/data/1/export.json",
    "/pages/1/history.json",
]


@pytest.mark.parametrize("path", GET_PATHS)
def test_screens_render_for_editor(editor, path):
    response = editor.get(path)
    assert response.status_code == 200, f"{path}: {response.status_code}"


@pytest.mark.parametrize("path", ["/users/", "/settings/"])
def test_admin_screens(admin, editor, path):
    assert admin.get(path).status_code == 200
    assert editor.get(path).status_code == 403


def test_anonymous_is_sent_to_login(app):
    client = app.test_client()
    assert client.get("/pages/").status_code == 302
    assert "/login" in client.get("/pages/").headers["Location"]
    assert client.get("/preview/site/").status_code == 302
    assert client.get("/login").status_code == 200
    assert client.post("/pages/1/save", json={"title": "x"}).status_code == 401


def test_bad_login_and_open_redirect(app):
    client = app.test_client()
    assert client.post("/login", data={"username": "admin", "password": "wrong"}).status_code == 200
    response = client.post("/login?next=//evil.example", data={"username": "admin", "password": "password123"})
    assert response.headers["Location"] == "/"


def test_viewer_can_read_but_not_write(viewer):
    assert viewer.get("/pages/1").status_code == 200
    assert viewer.post("/preview/render", json={"page_id": 1, "page": {}}).status_code == 200
    assert viewer.post("/components/preview", json={"template": "<b>x</b>", "fields": []}).status_code == 200
    for method, path, kwargs in [
        ("post", "/pages/1/save", {"json": {"title": "Hacked"}}),
        ("post", "/pages/1/publish", {}), ("post", "/pages/1/delete", {}),
        ("post", "/themes/1/tokens", {"json": {"tokens": []}}),
        ("post", "/data/1/rows", {"json": {}}), ("patch", "/data/1/rows/1", {"json": {"data": {"name": "x"}}}),
        ("post", "/export/run", {}), ("post", "/media-library/upload", {}),
        ("post", "/components/1", {"json": {}}), ("post", "/data/1/delete", {}),
    ]:
        assert getattr(viewer, method)(path, **kwargs).status_code == 403, path
    assert db.session.get(Page, 1).title == "Home"


def test_page_save_publish_cycle(editor):
    page = Page.query.filter_by(path="/about/").one()
    payload = {"title": "About us", "slug": "about-us", "parent_id": page.parent_id, "mode": "blocks",
               "blocks": [{"type": "heading", "props": {"text": "Hi"}}, {"bogus": 1}],
               "meta": {"title": "T", "description": "D", "head": ""}, "show_in_nav": True}
    data = editor.post(f"/pages/{page.id}/save", json=payload).get_json()
    assert data == {"ok": True, "status": "changed", "path": "/about-us/", "slug": "about-us"}
    db.session.refresh(page)
    assert len(page.blocks) == 1 and page.blocks[0]["id"].startswith("b_")
    assert editor.post(f"/pages/{page.id}/publish", json={}).get_json()["status"] == "published"
    history = editor.get(f"/pages/{page.id}/history.json").get_json()["revisions"]
    assert history[0]["label"] == "Published"
    assert editor.post(f"/pages/{page.id}/save", json={"title": ""}).status_code == 400


def test_page_path_conflicts_are_rejected(editor):
    about = Page.query.filter_by(path="/about/").one()
    response = editor.post(f"/pages/{about.id}/save", json={"title": "About", "slug": "team", "parent_id": about.parent_id})
    assert response.status_code == 400 and "already used" in response.get_json()["error"]
    db.session.expire_all()
    assert db.session.get(Page, about.id).path == "/about/"


def test_move_page_updates_descendant_paths_and_blocks_cycles(editor):
    team = Page.query.filter_by(path="/team/").one()
    about = Page.query.filter_by(path="/about/").one()
    member = Page.query.filter_by(path="/team/{row}/").one()
    response = editor.post("/pages/reorder", json={"id": team.id, "parent_id": about.id, "order": [team.id]})
    assert response.get_json()["path"] == "/about/team/"
    db.session.expire_all()
    assert db.session.get(Page, member.id).path == "/about/team/{row}/"
    response = editor.post("/pages/reorder", json={"id": about.id, "parent_id": member.id, "order": [about.id]})
    assert response.status_code == 400


def test_create_duplicate_delete_page(editor):
    response = editor.post("/pages/new", data={"title": "Services"})
    assert response.status_code == 302
    page = Page.query.filter_by(title="Services").one()
    assert page.path == "/services/" and page.status == "draft"
    editor.post(f"/pages/{page.id}/duplicate")
    copy = Page.query.filter_by(title="Services (copy)").one()
    assert copy.path == "/services-copy/"
    team = Page.query.filter_by(path="/team/").one()
    editor.post(f"/pages/{team.id}/delete")
    db.session.expire_all()
    assert Page.query.filter_by(path="/{row}/").count() == 1  # collection child moved up a level


def test_preview_renders_unsaved_state_without_saving(editor):
    page = Page.query.filter_by(path="/about/").one()
    data = editor.post("/preview/render", json={"page_id": page.id, "page": {
        "mode": "code", "source": "<p>UNSAVED {{ site.name }}</p>{% bad %}"}}).get_json()
    assert "UNSAVED My Site" not in data["html"]  # syntax error stops the whole source
    assert data["errors"] and "g-render-error" in data["html"]
    data = editor.post("/preview/render", json={"page_id": page.id, "page": {
        "mode": "code", "source": "<p>UNSAVED {{ site.name }}</p>"}}).get_json()
    assert "UNSAVED My Site" in data["html"] and data["errors"] == []
    db.session.expire_all()
    assert db.session.get(Page, page.id).mode == "blocks"


def test_convert_block_to_html(editor):
    data = editor.post("/preview/block", json={"page_id": 1, "block": {
        "id": "x", "type": "button", "props": {"label": "Go", "url": "/team/"}}}).get_json()
    assert 'class="g-button g-button-primary" href="/team/"' in data["html"] and "data-block" not in data["html"]


def test_theme_lifecycle(editor):
    tokens = [{"name": "Color Primary", "label": "P", "type": "color", "value": "#ff0000;}body{x"}]
    assert editor.post("/themes/1/tokens", json={"tokens": tokens}).get_json()["tokens"][0]["name"] == "color-primary"
    css = editor.get("/preview/site/assets/theme.css").get_data(as_text=True)
    assert "--color-primary: #ff0000bodyx;" in css  # cannot break out of the declaration
    bundle = editor.get("/themes/1/export.json").get_data()
    response = editor.post("/themes/import", data={"file": (io.BytesIO(bundle), "t.theme.json")},
                           content_type="multipart/form-data")
    assert response.status_code == 302
    assert Theme.query.count() == 2
    copy = Theme.query.filter(Theme.id != 1).one()
    assert [l.name for l in copy.layouts] == ["Blank", "Default"] and len(copy.partials) == 2
    editor.post(f"/themes/1/delete")
    assert Theme.query.count() == 2  # active theme is protected
    editor.post(f"/themes/{copy.id}/activate")
    editor.post("/themes/1/delete")
    assert Theme.query.count() == 1
    assert editor.get("/preview/site/").status_code == 200  # pages fall back to the new theme's layout


def test_asset_save_restore_and_rules(editor):
    layout = Layout.query.filter_by(name="Default").first()
    url = f"/themes/assets/layout/{layout.id}"
    original = layout.source
    assert editor.post(url, json={"name": "Default", "source": original}).status_code == 200
    assert editor.post(url, json={"name": "Default", "source": "<html>{{ content }}</html>"}).status_code == 200
    assert editor.post(url, json={"name": "Blank", "source": "x"}).status_code == 400
    from granitecms.services import revisions
    history = revisions.history("layout", layout.id)
    assert len(history) == 2
    editor.post(f"{url}/restore/{history[-1].id}")
    db.session.expire_all()
    assert db.session.get(Layout, layout.id).source == original
    response = editor.post("/themes/assets/partial/new", data={"theme_id": 1, "name": "Side Bar!"})
    assert Partial.query.filter_by(name="side_bar").count() == 1
    sheet = Stylesheet.query.first()
    editor.post(f"/themes/assets/stylesheet/{sheet.id}", json={"name": "Theme", "source": "x{}", "enabled": False})
    assert ".site-header {" not in editor.get("/preview/site/assets/theme.css").get_data(as_text=True)


def test_component_save_preview_delete(editor):
    payload = {"name": "Callout", "template": "<b>{{ title }}</b>{{ children }}", "is_container": True,
               "fields": [{"label": "Title", "type": "text", "default": "Hey"}, {"label": "Page", "key": "page"}]}
    html = editor.post("/components/preview", json=payload).get_json()["html"]
    assert "<b>Hey</b>" in html and "Child blocks appear here" in html
    data = editor.post("/components/1", json=payload).get_json()
    assert [f["key"] for f in data["fields"]] == ["title"]  # reserved name dropped
    editor.post("/components/1/delete")
    assert Component.query.count() == 0
    assert "unknown block type" in editor.get("/preview/site/about/").get_data(as_text=True)


def test_table_rows_and_schema(editor):
    row = editor.post("/data/1/rows", json={"data": {"name": "New Person"}}).get_json()["row"]
    assert row["data"]["name"] == "New Person"
    url = f"/data/1/rows/{row['id']}"
    assert editor.patch(url, json={"data": {"joined": "2024-13-01"}}).status_code == 400
    assert editor.patch(url, json={"data": {"email": "nope"}}).status_code == 400
    assert editor.patch(url, json={"data": {"name": ""}}).status_code == 400  # required
    assert editor.patch(url, json={"data": {"joined": "2024-03-01", "ghost": 1}}).get_json()["row"]["data"] == {
        "name": "New Person", "role": None, "department": None, "email": None, "bio": None, "joined": "2024-03-01"}
    assert editor.get("/preview/site/team/new-person/").status_code == 200
    table = db.session.get(DataTable, 1)
    columns = [c for c in table.columns if c["key"] != "bio"]
    columns[-1] = dict(columns[-1], type="number")  # joined: date -> number
    columns.append({"label": "Team Size", "type": "number"})
    data = editor.post("/data/1/schema", json={"name": "People", "slug": "team", "columns": columns}).get_json()
    assert data["cleared"] == 4 and data["columns"][-1]["key"] == "team_size"
    assert "bio" not in data["rows"][0]["data"]
    ids = [r["id"] for r in data["rows"]]
    editor.post("/data/1/rows/reorder", json={"ids": ids[::-1]})
    db.session.expire_all()
    assert [r.id for r in db.session.get(DataTable, 1).rows] == ids[::-1]
    assert editor.post("/data/1/rows/delete", json={"ids": ids[:2]}).get_json()["deleted"] == 2
    assert editor.post("/data/1/schema", json={"name": "People", "columns": []}).status_code == 400


def test_import_new_table_and_append(editor):
    csv = b"Product,Price,In stock\nWidget,9.50,yes\nGadget,n/a,no\n"
    response = editor.post("/data/import", data={"file": (io.BytesIO(csv), "price_list.csv")},
                           content_type="multipart/form-data")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "2 rows found" in body and 'value="Price List"' in body
    token = body.split('name="token" value="')[1].split('"')[0]
    form = {"token": token, "name": "Products", "target_0": "__new__", "label_0": "Product", "type_0": "text",
            "target_1": "__new__", "label_1": "Price", "type_1": "number", "target_2": "__skip__"}
    assert editor.post("/data/import/apply", data=form).status_code == 302
    table = DataTable.query.filter_by(slug="products").one()
    assert table.column_keys == ["product", "price"]
    assert [r.data for r in table.rows] == [{"product": "Widget", "price": 9.5}, {"product": "Gadget", "price": None}]
    assert editor.post("/data/import/apply", data=form).status_code == 302  # token is single use
    assert DataTable.query.filter_by(name="Products").count() == 1

    response = editor.post("/data/import", data={"file": (io.BytesIO(b'[{"Product": "Thing", "price": 3}]'), "more.json"),
                                                 "table_id": table.id}, content_type="multipart/form-data")
    token = response.get_data(as_text=True).split('name="token" value="')[1].split('"')[0]
    editor.post("/data/import/apply", data={"token": token, "table_id": table.id, "mode": "append",
                                            "target_0": "product", "target_1": "price"})
    db.session.expire_all()
    assert len(db.session.get(DataTable, table.id).rows) == 3
    assert editor.post("/data/import/apply", data={"token": "../../etc/passwd"}).status_code == 400


def test_delete_table_unbinds_collection_page(editor):
    editor.post("/data/1/delete")
    member = Page.query.filter_by(slug="member").one()
    assert member.table_id is None and member.path == "/team/member/"
    assert DataRow.query.count() == 0


def test_media_upload_serve_delete(editor, app):
    response = editor.post("/media-library/upload", data={"files": [
        (io.BytesIO(b"<svg xmlns='http://www.w3.org/2000/svg'/>"), "Logo Mark.svg"),
        (io.BytesIO(b"alert(1)"), "evil.js"), (io.BytesIO(b"x"), "../../escape.png")]},
        content_type="multipart/form-data")
    data = response.get_json()
    assert data["rejected"] == ["evil.js"]
    assert [i["filename"] for i in data["items"]] == ["logo_mark.svg", "escape.png"]
    served = editor.get("/media/logo_mark.svg")
    assert served.status_code == 200 and "sandbox" in served.headers["Content-Security-Policy"]
    assert editor.get("/preview/site/media/logo_mark.svg").status_code == 200
    assert editor.get("/media/../../.env").status_code == 404
    item = Media.query.filter_by(filename="logo_mark.svg").one()
    assert editor.patch(f"/media-library/{item.id}", json={"alt": "Logo"}).get_json()["item"]["alt"] == "Logo"
    assert editor.delete(f"/media-library/{item.id}").status_code == 200
    import os
    assert not os.path.exists(os.path.join(app.config["MEDIA_DIR"], "logo_mark.svg"))


def test_export_run_and_status(editor):
    response = editor.post("/export/run")
    assert response.status_code == 302
    job = ExportJob.query.one()
    assert job.status == "done" and job.user.username == "editor"
    assert "Finished with no warnings" in editor.get(f"/export/{job.id}/status").get_data(as_text=True)
    assert editor.get(f"/export/{job.id}/download").status_code == 404  # no zip download any more
    assert editor.get("/export/").status_code == 200
    assert editor.get(f"/export/?job={job.id}").status_code == 200


def test_user_admin_rules(admin):
    admin.post("/users/new", data={"username": "newbie", "password": "longenough", "role": "editor"})
    user = User.query.filter_by(username="newbie").one()
    admin.post("/users/new", data={"username": "NEWBIE", "password": "longenough", "role": "editor"})
    assert User.query.count() == 4
    me = User.query.filter_by(username="admin").one()
    admin.post(f"/users/{me.id}", data={"role": "viewer", "active": "1"})
    admin.post(f"/users/{me.id}/delete")
    db.session.expire_all()
    assert db.session.get(User, me.id).role == "admin"  # last admin is protected
    admin.post(f"/users/{user.id}", data={"role": "viewer"})
    db.session.expire_all()
    assert db.session.get(User, user.id).active is False
    admin.post(f"/users/{user.id}/delete")
    assert User.query.count() == 3


def test_settings_validation(admin, tmp_path):
    form = {"site_name": "Acme", "base_url": "example.com", "link_style": "relative"}
    admin.post("/settings/", data=form)
    from granitecms.models import get_setting
    assert get_setting("site_name") == "My Site"
    form["base_url"] = "https://example.com/"
    form["export_dir"] = str(tmp_path / "custom-out")
    admin.post("/settings/", data=form)
    assert get_setting("base_url") == "https://example.com" and get_setting("link_style") == "relative"
    assert (tmp_path / "custom-out").is_dir()
    form["export_dir"] = "/"
    admin.post("/settings/", data=form)
    assert get_setting("export_dir") == str(tmp_path / "custom-out")


def test_only_admins_can_change_the_export_folder(editor, admin, tmp_path):
    from granitecms.models import get_setting
    assert editor.post("/settings/", data={"site_name": "X", "export_dir": str(tmp_path / "x")}).status_code == 403
    assert not get_setting("export_dir")
    admin.post("/settings/", data={"site_name": "X", "export_dir": str(tmp_path / "x")})
    editor.post("/export/run")
    assert (tmp_path / "x" / "index.html").is_file()


def test_preview_of_inactive_theme_keeps_that_theme(editor):
    from granitecms.services.seed import create_default_theme
    other = create_default_theme("Other", "other", active=False)
    other.tokens = [{"name": "color-primary", "label": "P", "type": "color", "value": "#123456"}]
    db.session.commit()
    html = editor.get(f"/preview/site/?theme={other.id}").get_data(as_text=True)
    assert f'href="/preview/site/assets/theme.css?theme={other.id}"' in html
    assert f'href="/preview/site/team/?theme={other.id}"' in html
    css = editor.get(f"/preview/site/assets/theme.css?theme={other.id}").get_data(as_text=True)
    assert "--color-primary: #123456;" in css
    assert "?theme=" not in editor.get("/preview/site/").get_data(as_text=True)  # active theme stays clean


def test_upload_to_unwritable_media_folder_explains_the_problem(editor, app, tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o555)
    app.config["MEDIA_DIR"] = str(locked)
    response = editor.post("/media-library/upload", data={"files": [(io.BytesIO(b"<svg/>"), "logo.svg")]},
                           content_type="multipart/form-data", headers={"Accept": "application/json"})
    assert response.status_code == 500
    assert "not allowed to write" in response.get_json()["error"] and str(locked) in response.get_json()["error"]
    assert Media.query.count() == 0


def test_publish_exports_the_site_when_the_setting_is_on(editor, app):
    from pathlib import Path
    from granitecms.models import ExportJob, set_setting
    out = Path(app.config["EXPORT_DIR"])
    page = Page.query.filter_by(path="/about/").one()
    editor.post(f"/pages/{page.id}/save", json={"title": "About the plant", "slug": "about", "parent_id": page.parent_id})
    data = editor.post(f"/pages/{page.id}/publish", json={}).get_json()
    assert data["export"]["folder"] == str(out)
    status = editor.get(f"/export/{data['export']['job_id']}/status.json").get_json()
    assert status["status"] == "done" and status["finished"] and status["files"] > 0
    assert "About the plant" in (out / "about" / "index.html").read_text()

    # Unpublishing takes the page off the exported site.
    assert editor.post(f"/pages/{page.id}/unpublish", json={}).get_json()["export"]["job_id"]
    assert not (out / "about" / "index.html").exists()

    # Bulk publish from the page list exports too.
    before = ExportJob.query.count()
    editor.post("/pages/bulk", data={"action": "publish", "ids": [page.id]})
    assert ExportJob.query.count() == before + 1 and (out / "about" / "index.html").exists()

    # With the setting off, publishing leaves the export folder alone.
    set_setting("export_on_publish", False)
    db.session.commit()
    editor.post(f"/pages/{page.id}/save", json={"title": "Changed again", "slug": "about", "parent_id": page.parent_id})
    assert editor.post(f"/pages/{page.id}/publish", json={}).get_json()["export"] is None
    assert ExportJob.query.count() == before + 1
    assert "Changed again" not in (out / "about" / "index.html").read_text()


def test_publish_reports_an_unusable_export_folder(editor, app):
    from granitecms.models import ExportJob, set_setting
    set_setting("export_dir", "/")
    db.session.commit()
    page = Page.query.filter_by(path="/about/").one()
    data = editor.post(f"/pages/{page.id}/publish", json={}).get_json()
    assert data["status"] == "published" and data["export"]["problem"]
    assert ExportJob.query.count() == 0


def test_admin_can_turn_automatic_export_off(admin):
    from granitecms.models import get_setting
    assert get_setting("export_on_publish") is True
    admin.post("/settings/", data={"site_name": "S", "link_style": "root", "export_media": "all"})
    assert get_setting("export_on_publish") is False
    admin.post("/settings/", data={"site_name": "S", "link_style": "root", "export_media": "all", "export_on_publish": "1"})
    assert get_setting("export_on_publish") is True


def test_footer_position_setting_changes_site_css(admin):
    base = {"site_name": "S", "link_style": "root", "export_media": "all"}
    css = lambda: admin.get("/preview/site/assets/theme.css").get_data(as_text=True)
    assert "Footer placement" not in css()
    admin.post("/settings/", data={**base, "footer_mode": "bottom"})
    assert "flex: 1 0 auto" in css() and "position: sticky" not in css().split("Footer placement")[1]
    admin.post("/settings/", data={**base, "footer_mode": "sticky"})
    assert "position: sticky; bottom: 0" in css().split("Footer placement")[1]
    admin.post("/settings/", data={**base, "footer_mode": "nonsense"})
    assert "Footer placement" not in css()


def test_footer_screen_saves_content_and_shows_it_on_the_site(editor, viewer, app):
    from granitecms.models import Partial, Theme, get_setting
    from granitecms.services import defaults
    # A theme made before the Footer screen existed still has the old footer partial.
    partial = Partial.query.filter_by(theme_id=Theme.active().id, name="footer").one()
    partial.source = defaults.LEGACY_FOOTER
    db.session.commit()
    assert editor.get("/footer/").status_code == 200
    payload = {"logos": [{"image": "unm.svg", "alt": "UNM <b>", "url": "unm.edu"},
                         {"image": "partner.png", "alt": "Partner", "url": ""}, {"image": "", "alt": "skipped"}],
               "links": [{"label": "Contact", "url": "mailto:info@example.edu"}, {"label": "", "url": ""}],
               "text": "© {year} Project\nFunded by someone", "logo_height": 60}
    assert viewer.post("/footer/save", json=payload).status_code == 403
    data = editor.post("/footer/save", json=payload).get_json()
    assert data["ok"] and data["connected"] and data["upgraded"] == 1
    assert [l["url"] for l in data["data"]["logos"]] == ["https://unm.edu", ""]
    assert len(get_setting("footer")["logos"]) == 2 and len(get_setting("footer")["links"]) == 1

    html = editor.get("/preview/site/").get_data(as_text=True)
    assert '<a href="https://unm.edu"><img src="/preview/site/media/unm.svg" alt="UNM &lt;b&gt;"></a>' in html
    assert '<img src="/preview/site/media/partner.png" alt="Partner">' in html
    assert '<a href="mailto:info@example.edu">Contact</a>' in html
    from granitecms.utils import utcnow
    assert f"<p>© {utcnow().year} Project</p>" in html and "<p>Funded by someone</p>" in html
    assert "--footer-logo-height: 60px" in editor.get("/preview/site/assets/theme.css").get_data(as_text=True)

    bad = editor.post("/footer/save", json={"logos": [{"image": "x.png", "url": "javascript:alert(1)"}]})
    assert bad.status_code == 400 and "not a web address" in bad.get_json()["error"]
    assert editor.post("/footer/save", json={"links": [{"label": "Only label", "url": ""}]}).status_code == 400
    assert editor.post("/footer/save", json={"logo_height": 999}).status_code == 400
    assert len(get_setting("footer")["logos"]) == 2


def test_footer_screen_leaves_a_custom_footer_alone_until_asked(editor):
    from granitecms.models import Partial, Revision, Theme
    partial = Partial.query.filter_by(theme_id=Theme.active().id, name="footer").one()
    partial.source = "<footer>Hand written</footer>"
    db.session.commit()
    data = editor.post("/footer/save", json={"text": "Hello"}).get_json()
    assert data["connected"] is False and data["upgraded"] == 0
    assert "Hand written" in editor.get("/preview/site/").get_data(as_text=True)
    assert "does not show this content" in editor.get("/footer/").get_data(as_text=True)
    assert editor.post("/footer/connect", json={}).get_json()["ok"]
    html = editor.get("/preview/site/").get_data(as_text=True)
    assert "<p>Hello</p>" in html and "Hand written" not in html
    kept = [r.snapshot["source"] for r in Revision.query.filter_by(entity_type="partial", entity_id=partial.id)]
    assert "<footer>Hand written</footer>" in kept


def test_footer_logo_alignment_and_spacing(editor):
    from granitecms.models import get_setting
    css = lambda: editor.get("/preview/site/assets/theme.css").get_data(as_text=True)
    assert "justify-content:var(--footer-logo-align,flex-start)" in css() and "--footer-logo-gap:" not in css()
    logos = [{"image": "a.png", "alt": "A", "url": ""}]
    data = editor.post("/footer/save", json={"logos": logos, "logo_align": "center", "logo_gap": 0}).get_json()
    assert data["data"]["logo_align"] == "center" and data["data"]["logo_gap"] == 0 and data["data"]["logo_height"] == 48
    assert "--footer-logo-gap: 0px; --footer-logo-align: center;" in css()
    editor.post("/footer/save", json={"logos": logos, "logo_align": "spread", "logo_gap": 64, "logo_height": 60})
    assert ":root { --footer-logo-height: 60px; --footer-logo-gap: 64px; --footer-logo-align: space-between; }" in css()
    assert editor.post("/footer/save", json={"logo_align": "diagonal"}).status_code == 400
    assert editor.post("/footer/save", json={"logo_gap": 500}).status_code == 400
    assert get_setting("footer")["logo_align"] == "spread"
    # A footer saved before these options existed keeps the old look.
    from granitecms.services.renderer import footer_content
    old = footer_content({"logos": logos, "logo_height": 48})
    assert old["logo_align"] == "left" and old["logo_gap"] == 32


def test_header_screen_puts_a_logo_in_the_navigation_bar(editor, viewer):
    from granitecms.models import Partial, Theme, get_setting
    from granitecms.services import defaults
    partial = Partial.query.filter_by(theme_id=Theme.active().id, name="header").one()
    partial.source = defaults.LEGACY_HEADER  # a theme made before the Header screen existed
    db.session.commit()
    assert editor.get("/header/").status_code == 200
    assert viewer.post("/header/save", json={"logo": "howl.svg"}).status_code == 403
    data = editor.post("/header/save", json={"logo": "howl.svg", "logo_height": 44, "show_title": True}).get_json()
    assert data["ok"] and data["connected"] and data["upgraded"] == 1 and data["data"]["missing"] is True
    html = editor.get("/preview/site/").get_data(as_text=True)
    assert ('<a class="site-brand" href="/preview/site/"><img class="site-logo" src="/preview/site/media/howl.svg" alt="">'
            '<span>My Site</span></a>') in html
    assert "--header-logo-height: 44px" in editor.get("/preview/site/assets/theme.css").get_data(as_text=True)

    # Logo only: the image carries the site name for screen readers.
    editor.post("/header/save", json={"logo": "howl.svg", "show_title": False})
    html = editor.get("/preview/site/").get_data(as_text=True)
    assert 'src="/preview/site/media/howl.svg" alt="My Site"></a>' in html and "<span>My Site</span>" not in html

    # No logo: the name always shows, whatever was asked.
    editor.post("/header/save", json={"logo": "", "show_title": False})
    assert get_setting("header")["show_title"] is True
    html = editor.get("/preview/site/").get_data(as_text=True)
    assert '<a class="site-brand" href="/preview/site/"><span>My Site</span></a>' in html
    assert editor.post("/header/save", json={"logo": "x.png", "logo_height": 5}).status_code == 400


def test_header_screen_leaves_a_custom_header_alone_until_asked(editor):
    from granitecms.models import Partial, Theme
    partial = Partial.query.filter_by(theme_id=Theme.active().id, name="header").one()
    partial.source = "<header>Hand written</header>"
    db.session.commit()
    data = editor.post("/header/save", json={"logo": "howl.svg"}).get_json()
    assert data["connected"] is False and data["upgraded"] == 0
    assert "does not show this logo" in editor.get("/header/").get_data(as_text=True)
    assert editor.post("/header/connect", json={}).get_json()["ok"]
    html = editor.get("/preview/site/").get_data(as_text=True)
    assert "howl.svg" in html and "Hand written" not in html


# --- security hardening -----------------------------------------------------

def test_login_is_throttled_after_repeated_failures(app):
    client = app.test_client()
    for _ in range(5):
        assert client.post("/login", data={"username": "admin", "password": "wrong"}).status_code == 200
    blocked = client.post("/login", data={"username": "Admin", "password": "password123"})
    assert blocked.status_code == 429 and b"Too many failed" in blocked.data
    # Another account from the same address is not affected.
    assert client.post("/login", data={"username": "editor", "password": "password123"}).status_code == 302


def test_successful_login_clears_the_failure_count(app):
    client = app.test_client()
    for _ in range(4):
        client.post("/login", data={"username": "admin", "password": "wrong"})
    assert client.post("/login", data={"username": "admin", "password": "password123"}).status_code == 302
    client.post("/logout")
    for _ in range(4):
        assert client.post("/login", data={"username": "admin", "password": "wrong"}).status_code == 200
    assert client.post("/login", data={"username": "admin", "password": "password123"}).status_code == 302


def test_login_works_when_the_throttle_table_is_missing(app):
    from granitecms.models import LoginAttempt
    LoginAttempt.__table__.drop(db.engine)
    client = app.test_client()
    assert client.post("/login", data={"username": "admin", "password": "wrong"}).status_code == 200
    assert client.post("/login", data={"username": "admin", "password": "password123"}).status_code == 302


def test_security_headers_and_secure_cookies_behind_https_proxy(app):
    client = app.test_client()
    plain = client.get("/login")
    assert plain.headers["X-Content-Type-Options"] == "nosniff"
    assert plain.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert "Strict-Transport-Security" not in plain.headers
    assert "Secure" not in plain.headers.get("Set-Cookie", "")
    proxied = client.post("/login", data={"username": "admin", "password": "password123", "remember": "1"},
                          headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.9"})
    assert "Strict-Transport-Security" in proxied.headers
    cookies = proxied.headers.getlist("Set-Cookie")
    assert len(cookies) >= 2 and all("Secure" in c for c in cookies)


def test_forwarded_headers_are_ignored_from_untrusted_peers(app):
    client = app.test_client()
    response = client.get("/login", headers={"X-Forwarded-Proto": "https"},
                          environ_overrides={"REMOTE_ADDR": "198.51.100.7"})
    assert "Strict-Transport-Security" not in response.headers


def test_throttle_uses_the_forwarded_client_address(app):
    client = app.test_client()
    for _ in range(5):
        client.post("/login", data={"username": "admin", "password": "wrong"},
                    headers={"X-Forwarded-For": "6.6.6.6, 203.0.113.9"})
    assert client.post("/login", data={"username": "admin", "password": "password123"},
                       headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 429
    assert client.post("/login", data={"username": "admin", "password": "password123"},
                       headers={"X-Forwarded-For": "203.0.113.10"}).status_code == 302


def test_next_redirect_cannot_leave_the_site(app):
    client = app.test_client()
    for target in ("//evil.example", "/\\evil.example", "https://evil.example"):
        response = client.post("/login?next=" + target, data={"username": "admin", "password": "password123"})
        assert response.status_code == 302 and "evil" not in response.headers["Location"]
        client.post("/logout")


def test_deactivated_user_loses_access_immediately(app, admin, editor):
    assert editor.get("/pages/").status_code == 200
    user = User.query.filter_by(username="editor").one()
    admin.post(f"/users/{user.id}", data={"role": "editor", "email": ""})  # active box unticked
    assert editor.get("/pages/").status_code == 302


def test_password_change_signs_out_other_sessions(app):
    from conftest import login
    here, elsewhere = login(app.test_client(), "editor"), login(app.test_client(), "editor")
    response = here.post("/account", data={"email": "", "current_password": "password123",
                                           "new_password": "a-much-better-phrase"})
    assert response.status_code == 302
    assert here.get("/pages/").status_code == 200
    assert elsewhere.get("/pages/").status_code == 302


def test_weak_passwords_are_refused(app, admin):
    for weak in ("short1", "password123", "weakling99"):
        admin.post("/users/new", data={"username": "weakling99", "password": weak, "role": "viewer"})
        assert User.query.filter_by(username="weakling99").first() is None


def test_svg_upload_is_cleaned(app, editor):
    import io
    bad = (b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><script>alert(2)</script>'
           b'<a href="javascript:alert(3)"><rect width="5" height="5" onclick="x()"/></a></svg>')
    data = editor.post("/media-library/upload", data={"files": (io.BytesIO(bad), "logo.svg")}).get_json()
    assert data["cleaned"] == ["logo.svg"]
    saved = open(os.path.join(app.config["MEDIA_DIR"], data["items"][0]["filename"]), "rb").read()
    assert b"script" not in saved and b"onload" not in saved and b"onclick" not in saved and b"javascript" not in saved
    assert b"<rect" in saved

    good = b'<svg xmlns="http://www.w3.org/2000/svg"><!-- kept --><circle r="4"/></svg>'
    data = editor.post("/media-library/upload", data={"files": (io.BytesIO(good), "ok.svg")}).get_json()
    assert data["cleaned"] == []
    assert open(os.path.join(app.config["MEDIA_DIR"], data["items"][0]["filename"]), "rb").read() == good

    bomb = b'<!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>'
    assert editor.post("/media-library/upload", data={"files": (io.BytesIO(bomb), "bomb.svg")}).status_code == 400
    assert editor.post("/media-library/upload", data={"files": (io.BytesIO(b"not xml"), "x.svg")}).status_code == 400


def test_export_folder_cannot_be_a_system_or_shared_folder(app):
    from granitecms.services.exporter import check_export_dir
    for path in ("/etc/granite", "/usr/share/site", "/var", "/home", "/var/lib/site", "/tmp"):
        assert check_export_dir(path), path


# --- isolated preview -------------------------------------------------------

def _preview_address(client, path="/"):
    response = FlaskClient.get(client, "/preview/site" + path)
    assert response.status_code == 302
    return response.headers["Location"]


def test_preview_is_served_sandboxed_through_a_signed_address(app, editor):
    address = _preview_address(editor, "/team/")
    assert re.fullmatch(r"/preview/t/[^/]+/team/", address)
    anonymous = app.test_client()  # the sandboxed frame sends no sign-in cookie
    page = anonymous.get(address)
    assert page.status_code == 200
    policy = page.headers["Content-Security-Policy"]
    assert policy.startswith("sandbox ") and "allow-scripts" in policy and "allow-same-origin" not in policy
    assert page.headers["Referrer-Policy"] == "no-referrer"
    base = address[:-len("/team/")]
    html = page.get_data(as_text=True)
    assert f'href="{base}/assets/theme.css"' in html and f'href="{base}/"' in html
    css = anonymous.get(base + "/assets/theme.css")
    assert css.status_code == 200 and css.headers["Access-Control-Allow-Origin"] == "*"
    assert anonymous.get(base + "/data/team.json").status_code == 200
    # The pass opens the preview and nothing else.
    assert anonymous.get("/pages/").status_code == 302
    assert anonymous.post(base + "/").status_code in (302, 405)


def test_preview_pass_is_refused_when_forged_or_revoked(app, admin, editor):
    address = _preview_address(editor)
    anonymous = app.test_client()
    assert anonymous.get("/preview/t/not-a-real-pass/").status_code == 403
    assert anonymous.get(address[:-6] + "AAAAA/").status_code == 403
    assert anonymous.get(address).status_code == 200
    user = User.query.filter_by(username="editor").one()
    admin.post(f"/users/{user.id}", data={"role": "editor", "email": ""})  # deactivate
    assert anonymous.get(address).status_code == 403


def test_admin_screens_sandbox_their_preview_frames(app, editor):
    theme = Theme.query.first()
    page = Page.query.first()
    for url in (f"/pages/{page.id}", f"/themes/{theme.id}", "/footer/", "/header/"):
        html = editor.get(url).get_data(as_text=True)
        frames = re.findall(r"<iframe[^>]*>", html)
        assert frames, url
        for frame in frames:
            assert 'sandbox="allow-scripts' in frame and "allow-same-origin" not in frame, (url, frame)
    data = editor.post("/preview/render", json={"page_id": page.id, "page": {}}).get_json()
    assert "/preview/t/" in data["html"] and "/preview/site" not in data["html"]


def test_social_icons_in_header_and_footer(editor, app):
    from granitecms.models import Partial, Theme, get_setting
    from granitecms.services import defaults
    # A theme from before this feature has the earlier standard header and footer.
    theme = Theme.active()
    Partial.query.filter_by(theme_id=theme.id, name="header").one().source = defaults.HEADER_BEFORE_SOCIAL
    Partial.query.filter_by(theme_id=theme.id, name="footer").one().source = defaults.FOOTER_BEFORE_SOCIAL
    db.session.commit()
    assert "Social icons" in editor.get("/header/").get_data(as_text=True)
    assert "Social icons" in editor.get("/footer/").get_data(as_text=True)

    profiles = {"facebook": "facebook.com/example", "youtube": "https://youtube.com/@example", "email": "info@example.org"}
    data = editor.post("/header/save", json={"social": {"show": True, "shape": "circle", "profiles": profiles}}).get_json()
    assert data["ok"] and data["social_connected"] and data["upgraded"] == 1
    assert data["data"]["social"]["show"] is True and data["data"]["social"]["profiles"]["facebook"] == "facebook.com/example"
    html = editor.get("/preview/site/").get_data(as_text=True)
    header, footer = html.split("</header>")[0], html.split("<footer")[1]
    assert 'class="g-social site-social g-social-circle g-social-m g-social-color-text g-align-left"' in header
    assert header.count("g-social-link") == 3 and 'href="https://facebook.com/example" target="_blank"' in header
    assert 'href="mailto:info@example.org">' in header
    assert "g-social" not in footer  # not switched on there

    # The footer shares the addresses and has its own look.
    data = editor.post("/footer/save", json={"social": {"show": True, "size": "l", "align": "center"}}).get_json()
    assert data["ok"] and data["social_connected"] and data["data"]["social"]["profiles"]["youtube"]
    html = editor.get("/preview/site/").get_data(as_text=True)
    assert "g-social-l g-social-color-text g-align-center" in html.split("<footer")[1]
    assert "g-social-circle" in html.split("</header>")[0]
    assert get_setting("social")["header"]["show"] is True

    bad = editor.post("/header/save", json={"social": {"show": True, "profiles": {"x": "javascript:alert(1)"}}})
    assert bad.status_code == 400 and "X address" in bad.get_json()["error"]
    assert get_setting("social")["profiles"] == profiles

    # Switched off: nothing is shown, and the addresses are kept.
    editor.post("/header/save", json={"social": {"show": False}})
    assert "g-social" not in editor.get("/preview/site/").get_data(as_text=True).split("</header>")[0]
    assert get_setting("social")["profiles"] == profiles


def test_social_icons_need_a_place_in_a_custom_header(editor):
    from granitecms.models import Partial, Theme
    partial = Partial.query.filter_by(theme_id=Theme.active().id, name="header").one()
    partial.source = "<header>{{ site.header.logo }} Hand written</header>"
    db.session.commit()
    data = editor.post("/header/save", json={"social": {"show": True, "profiles": {"x": "x.com/example"}}}).get_json()
    assert data["ok"] and data["connected"] and not data["social_connected"] and data["upgraded"] == 0
    assert "Hand written" in Partial.query.get(partial.id).source


def test_media_picker_can_list_videos_only(editor):
    import io
    files = [(io.BytesIO(b"\x00\x00\x00\x18ftypmp42"), "Clip One.mp4"), (io.BytesIO(b"GIF89a"), "dot.gif")]
    for data, name in files:
        assert editor.post("/media-library/upload", data={"files": (data, name)},
                           content_type="multipart/form-data").status_code == 200
    names = lambda query: [i["filename"] for i in editor.get("/media-library/list.json" + query).get_json()["items"]]
    assert names("?kind=video") == ["clip_one.mp4"]
    assert "dot.gif" in names("?kind=image") and "clip_one.mp4" not in names("?images=1")
    assert {"clip_one.mp4", "dot.gif"} <= set(names(""))
