import json
import re
from pathlib import Path

from granitecms.extensions import db
from granitecms.models import ExportJob, Media, Page, set_setting
from granitecms.services.exporter import start_export


def run(app):
    job = start_export()
    return db.session.get(ExportJob, job.id)


def test_export_writes_full_tree(app):
    job = run(app)
    assert job.status == "done", job.log
    out = Path(job.output_dir)
    for rel in ("index.html", "about/index.html", "team/index.html", "team/avery-stone/index.html",
                "team/jordan-reyes/index.html", "assets/theme.css", "data/team.json", "404.html"):
        assert (out / rel).is_file(), rel
    assert not (out / "team" / "{row}").exists()
    rows = json.loads((out / "data/team.json").read_text())
    assert rows[0]["name"] == "Avery Stone" and rows[0]["_url"] == "/team/avery-stone/"
    assert job.warning_count == 0, job.log
    assert out == Path(app.config["EXPORT_DIR"])  # written straight into the folder, no sub-folder
    assert not list(out.glob("*.zip"))


def test_export_overwrites_conflicts_and_leaves_other_files(app):
    out = Path(app.config["EXPORT_DIR"])
    (out / "index.html").write_text("OLD APACHE PAGE")
    (out / "keep-me.txt").write_text("mine")
    (out / "team").mkdir()
    (out / "team" / "notes.txt").write_text("mine too")
    job = run(app)
    assert job.status == "done", job.log
    assert "OLD APACHE PAGE" not in (out / "index.html").read_text()
    assert "Overwrote 1 existing file(s)" in job.log and "index.html" in job.log
    assert (out / "keep-me.txt").read_text() == "mine"
    assert (out / "team" / "notes.txt").read_text() == "mine too"
    job = run(app)
    assert "Overwrote" not in job.log  # second run only replaces its own files


def test_export_removes_only_its_own_stale_files(app):
    out = Path(app.config["EXPORT_DIR"])
    run(app)
    (out / "about" / "extra.txt").write_text("not from the CMS")
    for path in ("/about/", "/team/"):
        Page.query.filter_by(path=path).one().unpublish()
    Page.query.filter_by(path="/team/{row}/").one().unpublish()
    db.session.commit()
    job = run(app)
    assert job.status == "done", job.log
    assert "Removed 5 file(s)" in job.log
    assert not (out / "team").exists()  # emptied folders are cleaned up
    assert not (out / "about" / "index.html").exists()
    assert (out / "about" / "extra.txt").read_text() == "not from the CMS"
    assert (out / "index.html").is_file()


def test_export_blocked_by_folder_writes_nothing(app):
    out = Path(app.config["EXPORT_DIR"])
    (out / "404.html").mkdir()
    job = run(app)
    assert job.status == "failed" and "a folder with that name is in the way" in job.log
    assert not (out / "index.html").exists()


def test_unsafe_export_folders_are_refused(app, tmp_path):
    from granitecms.services.exporter import check_export_dir
    import granitecms
    package = Path(granitecms.__file__).parent
    for bad in ("/", "relative/path", str(package), str(package.parent), str(package / "static"),
                app.config["MEDIA_DIR"], str(Path(app.config["MEDIA_DIR"]).parent)):
        assert check_export_dir(bad), bad
    assert check_export_dir(tmp_path / "site" / "public") is None
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o555)
    assert "permission" in check_export_dir(locked)
    set_setting("export_dir", str(locked))
    db.session.commit()
    job = run(app)
    assert job.status == "failed" and "permission" in job.log


def test_every_internal_link_resolves_in_relative_mode(app):
    set_setting("link_style", "relative")
    db.session.commit()
    job = run(app)
    out = Path(job.output_dir)
    checked = 0
    for page in out.rglob("*.html"):
        for link in re.findall(r'(?:href|src)="([^"#]+)"', page.read_text()):
            if re.match(r"^[a-z]+:", link) or link.startswith("//"):
                continue
            assert not link.startswith("/"), f"{page}: {link} is not relative"
            assert (page.parent / link.split("?")[0]).resolve().is_file(), f"{page}: {link}"
            checked += 1
    assert checked > 20


def test_absolute_links_and_sitemap(app):
    set_setting("link_style", "absolute")
    set_setting("base_url", "https://example.com")
    db.session.commit()
    job = run(app)
    out = Path(job.output_dir)
    assert 'href="https://example.com/team/"' in (out / "index.html").read_text()
    assert "<loc>https://example.com/team/avery-stone/</loc>" in (out / "sitemap.xml").read_text()


def test_template_error_fails_export_and_writes_nothing(app):
    page = Page.query.filter_by(path="/about/").one()
    page.mode, page.source = "code", "{% for %}"
    page.publish()
    db.session.commit()
    job = run(app)
    assert job.status == "failed"
    assert "template error" in job.log and "About" in job.log
    assert list(Path(app.config["EXPORT_DIR"]).iterdir()) == []


def test_broken_links_and_missing_media_are_warnings(app):
    page = Page.query.filter_by(path="/about/").one()
    page.mode, page.source = "code", '<a href="/nowhere/">x</a><img src="/media/gone.png">'
    page.publish()
    db.session.commit()
    job = run(app)
    assert job.status == "done"
    assert job.warning_count == 2
    assert "Broken link in /about/index.html: /nowhere/" in job.log
    assert "/media/gone.png" in job.log


def test_media_copied_all_or_referenced(app):
    media = Path(app.config["MEDIA_DIR"])
    for name in ("used.png", "unused.png"):
        (media / name).write_bytes(b"png")
        db.session.add(Media(filename=name, original_name=name, mime="image/png", size=3))
    page = Page.query.filter_by(path="/about/").one()
    page.blocks = [{"id": "i", "type": "image", "props": {"src": "used.png", "alt": "x"}}]
    page.publish()
    set_setting("export_media", "referenced")
    db.session.commit()
    out = Path(run(app).output_dir)
    assert (out / "media/used.png").is_file() and not (out / "media/unused.png").exists()
    set_setting("export_media", "all")
    db.session.commit()
    out = Path(run(app).output_dir)
    assert (out / "media/unused.png").is_file()
    set_setting("export_media", "referenced")
    db.session.commit()
    run(app)
    assert not (out / "media/unused.png").exists() and (out / "media/used.png").is_file()


def test_no_published_pages_fails(app):
    for page in Page.query.all():
        page.unpublish()
    db.session.commit()
    job = run(app)
    assert job.status == "failed" and "No published pages" in job.log


def test_exported_stylesheet_link_changes_when_the_css_does(app):
    import re
    from pathlib import Path
    from granitecms.models import set_setting
    from granitecms.services.exporter import start_export
    out = Path(app.config["EXPORT_DIR"])
    assert start_export().status == "done"
    first = re.search(r'href="/assets/theme\.css\?v=([0-9a-f]{10})"', (out / "index.html").read_text()).group(1)
    assert start_export().status == "done"
    assert f"theme.css?v={first}" in (out / "index.html").read_text()  # unchanged CSS keeps its version
    set_setting("footer_mode", "bottom")
    db.session.commit()
    job = start_export()
    assert job.status == "done" and job.warning_count == 0
    assert f"theme.css?v={first}" not in (out / "index.html").read_text()
    assert "theme.css?v=" in (out / "team" / "index.html").read_text()


def test_hero_background_image_is_exported_with_working_link(app):
    (Path(app.config["MEDIA_DIR"]) / "hills.png").write_bytes(b"png")
    db.session.add(Media(filename="hills.png", original_name="hills.png", mime="image/png", size=3))
    page = Page.query.filter_by(path="/about/").one()
    page.blocks = [{"id": "h", "type": "hero", "props": {"title": "Hills", "background_image": "hills.png"}}]
    page.publish()
    set_setting("export_media", "referenced")
    set_setting("link_style", "relative")
    db.session.commit()
    job = run(app)
    assert job.status == "done" and job.warning_count == 0, job.log
    out = Path(job.output_dir)
    assert (out / "media/hills.png").is_file()
    assert "url('../media/hills.png')" in (out / "about/index.html").read_text()


def test_gallery_images_are_exported(app):
    from granitecms.models import DataTable
    for name in ("one.png", "two.png", "spare.png"):
        (Path(app.config["MEDIA_DIR"]) / name).write_bytes(b"png")
        db.session.add(Media(filename=name, original_name=name, mime="image/png", size=3))
    team = DataTable.query.filter_by(slug="team").one()
    team.columns = [*team.columns, {"key": "shots", "label": "Shots", "type": "gallery", "required": False, "options": []}]
    team.rows[0].data = {**team.rows[0].data, "shots": ["one.png", "two.png"]}
    member = Page.query.filter_by(slug="member").one()
    member.blocks = [{"id": "g", "type": "gallery", "props": {"column": "shots"}}]
    member.publish()
    set_setting("export_media", "referenced")
    set_setting("link_style", "relative")
    db.session.commit()
    job = run(app)
    assert job.status == "done" and job.warning_count == 0, job.log
    out = Path(job.output_dir)
    assert (out / "media/one.png").is_file() and (out / "media/two.png").is_file()
    assert not (out / "media/spare.png").exists()
    html = (out / "team/avery-stone/index.html").read_text()
    assert 'href="../../media/one.png"' in html and 'src="../../media/two.png"' in html
    assert json.loads((out / "data/team.json").read_text())[0]["shots"] == ["one.png", "two.png"]
