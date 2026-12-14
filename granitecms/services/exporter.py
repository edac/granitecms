"""Static site export: render every published page and write a self-contained tree."""
import fcntl
import json
import os
import re
import shutil
import threading
import traceback
from pathlib import Path
from types import SimpleNamespace

from flask import current_app

from ..extensions import db
from ..models import ExportJob, Media, get_setting
from ..utils import utcnow
from .renderer import THEME_CSS_PATH, SiteRenderer, link_transform, rewrite_urls, split_suffix

MANIFEST = ".granitecms-export.json"
_LINK = re.compile(r"""(?:href|src)\s*=\s*["'](/(?!/)[^"']*)["']""", re.I)
_MEDIA_REF = re.compile(r"""/media/([^"')\s?#<>]+)""")

NOT_FOUND_BLOCKS = [{"id": "nf", "type": "section", "props": {"align": "center", "padding": "xl"}, "children": [
    {"id": "nf1", "type": "heading", "props": {"text": "Page not found", "level": "h1"}},
    {"id": "nf2", "type": "richtext", "props": {"html": "<p>The page you were looking for does not exist.</p>"}},
    {"id": "nf3", "type": "button", "props": {"label": "Back to the home page", "url": "/"}},
]}]


# Never written to, nor anything inside them.
SYSTEM_FOLDERS = tuple(Path(p) for p in (
    "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/boot", "/dev", "/proc", "/sys",
    "/run", "/root", "/var/lib", "/var/log", "/var/run", "/var/cache", "/var/spool", "/var/backups"))
# Fine to export into a folder below these, but not into them directly.
SHARED_FOLDERS = frozenset(Path(p) for p in ("/var", "/home", "/opt", "/srv", "/tmp", "/var/tmp", "/mnt", "/media"))


def export_root():
    """The folder the site is written into (Settings -> Export folder)."""
    return Path(get_setting("export_dir") or current_app.config["EXPORT_DIR"])


def check_export_dir(path):
    """Returns a reason the folder cannot be used as an export target, or None."""
    path = Path(path)
    if not path.is_absolute():
        return "The export folder has to be an absolute path."
    resolved = Path(os.path.realpath(path))
    app_root = Path(os.path.realpath(current_app.root_path)).parent
    media = Path(os.path.realpath(current_app.config["MEDIA_DIR"]))
    package = Path(os.path.realpath(current_app.root_path))
    if resolved == Path("/") or resolved == Path.home() or resolved in SHARED_FOLDERS:
        return f"{path} is not a safe export folder. Choose a folder that is only used for this site."
    if any(resolved == system or system in resolved.parents for system in SYSTEM_FOLDERS):
        return f"{path} is a system folder, so the site cannot be exported there."
    if resolved.parent == Path("/home"):
        return f"{path} is a home folder. Choose a folder inside it that is only used for this site."
    for protected in (app_root, media):
        if resolved == protected or resolved in protected.parents:
            return f"{path} contains the CMS itself or its uploads, so exporting there could overwrite them."
    if resolved == package or package in resolved.parents or resolved == media or media in resolved.parents:
        return f"{path} is inside the CMS program or uploads folder."
    try:
        resolved.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return f"The folder {path} could not be created ({exc.strerror})."
    if not os.access(resolved, os.W_OK | os.X_OK):
        return (f"The CMS does not have permission to write to {path}. "
                "Give the account that runs the CMS write access to that folder.")
    return None


def start_export(user_id=None):
    job = ExportJob(status="queued", user_id=user_id, log="")
    db.session.add(job)
    db.session.commit()
    if current_app.config.get("EXPORT_SYNC"):
        run_export(job.id)
    else:
        app = current_app._get_current_object()
        threading.Thread(target=_run_in_context, args=(app, job.id), daemon=True).start()
    return job


def _run_in_context(app, job_id):
    with app.app_context():
        try:
            run_export(job_id)
        finally:
            db.session.remove()


def export_after_publish(user_id=None):
    """Start an export because published content changed, if the setting asks for it.

    Returns None when automatic export is off, otherwise a dict the caller can show:
    {"job_id", "folder"} when an export started, or {"problem", "folder"} when it could not.
    """
    if not get_setting("export_on_publish"):
        return None
    root = export_root()
    problem = check_export_dir(root)
    if problem:
        return {"problem": problem, "folder": str(root)}
    job = start_export(user_id)
    return {"job_id": job.id, "folder": str(root)}


def run_export(job_id):
    # One export at a time, across all worker processes: two runs writing the same folder
    # could leave a mix of old and new files. A queued run waits and then exports the
    # content as it is when its turn comes.
    lock_path = os.path.join(current_app.config["TMP_DIR"], "export.lock")
    try:
        lock = open(lock_path, "a")
    except OSError:  # cannot lock (folder not writable): export anyway rather than leave the job queued
        return _run_export(job_id)
    with lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        db.session.expire_all()
        return _run_export(job_id)


class ExportFailed(Exception):
    pass


def _run_export(job_id):
    job = db.session.get(ExportJob, job_id)
    job.status = "running"
    warnings = 0

    def log(message, level="info"):
        prefix = {"warn": "WARN  ", "error": "ERROR "}.get(level, "")
        job.log += f"{prefix}{message}\n"
        db.session.commit()

    try:
        renderer = SiteRenderer(preview=False)
        if renderer.theme is None:
            raise ExportFailed("There is no theme. Create one before exporting.")
        style = get_setting("link_style")
        base_url = (get_setting("base_url") or "").rstrip("/")
        if style == "absolute" and not base_url:
            log("Link style is “absolute” but no base URL is set; using root-relative links.", "warn")
            warnings += 1
            style = "root"
        log(f"Theme: {renderer.theme.name} · link style: {style}")

        # ---- pre-flight: render everything in memory --------------------------
        routes = renderer.routes()
        if not routes:
            raise ExportFailed("No published pages to export.")
        files, seen = {}, {}
        for path, view, row in routes:
            if path in seen:
                raise ExportFailed(f"Two pages produce the same URL {path}: “{seen[path]}” and “{view.title}”.")
            seen[path] = view.title
            files[path + "index.html"] = renderer.render_page(view, row, path)
        log(f"Rendered {len(routes)} page(s)")

        if "/404/index.html" in files:
            files["/404.html"] = files["/404/index.html"]
        else:
            ghost = SimpleNamespace(
                id=0, slug="404", path="/404.html", url="/404.html", parent_id=None, position=0,
                show_in_nav=False, nav_label="", table_id=None, slug_column="", is_collection=False,
                is_home=False, is_published=True, updated_at=utcnow(), published_at=utcnow(),
                title="Page not found", mode="blocks", blocks=NOT_FOUND_BLOCKS, source="", css="",
                meta={}, layout_id=None, seo_title="Page not found", description="")
            files["/404.html"] = renderer.render_page(ghost, None, "/404.html")

        if renderer.errors:
            for where, message in renderer.errors:
                log(f"{where}: {message}", "error")
            raise ExportFailed(f"{len(renderer.errors)} template error(s). Nothing was written.")

        files[THEME_CSS_PATH] = renderer.theme_css()
        renderer.table("")  # make sure the table list is loaded
        for table in renderer._tables:
            rows = [{k: v for k, v in row.items() if k != "_slug"} for row in renderer.table_rows(table.slug)]
            files[f"/data/{table.slug}.json"] = json.dumps(rows, indent=2, ensure_ascii=False, default=str)
        if renderer._tables:
            log(f"Wrote {len(renderer._tables)} data table(s) as JSON")

        if base_url:
            urls = "".join(f"  <url><loc>{base_url}{path}</loc></url>\n" for path in sorted(seen))
            files["/sitemap.xml"] = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                                     '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     f"{urls}</urlset>\n")
        else:
            log("No base URL set in Settings; sitemap.xml skipped.")

        # ---- media ------------------------------------------------------------
        media_dir = Path(current_app.config["MEDIA_DIR"])
        available = {m.filename for m in Media.query.all()}
        referenced = set()
        for content in files.values():
            referenced.update(_MEDIA_REF.findall(content))
        missing = sorted(name for name in referenced if name not in available)
        for name in missing:
            log(f"Referenced media file is missing: /media/{name}", "warn")
        warnings += len(missing)
        to_copy = available if get_setting("export_media") == "all" else (referenced & available)

        # ---- link check -------------------------------------------------------
        known = set(seen) | {p for p in files} | {f"/media/{name}" for name in available}
        for file_path, content in files.items():
            if not file_path.endswith(".html"):
                continue
            for link in sorted(set(_LINK.findall(content))):
                target = split_suffix(link)[0]
                if target in known or target + "/" in known or target.startswith("/media/"):
                    continue
                log(f"Broken link in {file_path}: {link}", "warn")
                warnings += 1

        # ---- write straight into the export folder ------------------------------
        root = export_root()
        problem = check_export_dir(root)
        if problem:
            raise ExportFailed(problem)
        outputs = {}  # relative path -> bytes, or a Path to copy
        for file_path, content in files.items():
            transform = link_transform(style, file_path, base_url)
            if transform:
                content = rewrite_urls(content, transform)
            outputs[file_path.lstrip("/")] = content.encode("utf-8")
        for name in sorted(to_copy):
            if (media_dir / name).is_file():
                outputs[f"media/{name}"] = media_dir / name
        copied = sum(1 for value in outputs.values() if isinstance(value, Path))

        # Nothing is written if any target is blocked by a folder/file of the same name.
        for rel in outputs:
            target = root / rel
            if target.is_dir():
                raise ExportFailed(f"Cannot write {target}: a folder with that name is in the way.")
            for parent in target.relative_to(root).parents:
                if (root / parent).is_file():
                    raise ExportFailed(f"Cannot create the folder {root / parent}: a file with that name is in the way.")

        previous = _read_manifest(root)
        replaced = sorted(rel for rel in outputs if rel not in previous and (root / rel).exists())
        for rel, value in outputs.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(f".{target.name}.granite-tmp")
            if isinstance(value, Path):
                shutil.copyfile(value, temp)
            else:
                temp.write_bytes(value)
            os.chmod(temp, 0o644)
            os.replace(temp, target)  # readers never see a half-written file

        # Remove what an earlier export wrote that is no longer part of the site.
        # Files this CMS did not write are never deleted.
        removed = 0
        for rel in sorted(previous - set(outputs)):
            target = root / rel
            if target.is_file():
                target.unlink()
                removed += 1
                for parent in target.relative_to(root).parents:
                    folder = root / parent
                    if folder == root or any(folder.iterdir()):
                        break
                    folder.rmdir()
        (root / MANIFEST).write_text(json.dumps(
            {"exported_at": utcnow().isoformat() + "Z", "files": sorted(outputs)}, indent=1), encoding="utf-8")

        job.output_dir = str(root)
        job.page_count = len(routes)
        job.file_count = len(outputs)
        job.warning_count = warnings
        job.status = "done"
        log(f"Copied {copied} media file(s)")
        if replaced:
            shown = ", ".join(replaced[:8]) + (f" and {len(replaced) - 8} more" if len(replaced) > 8 else "")
            log(f"Overwrote {len(replaced)} existing file(s) that did not come from an earlier export: {shown}")
        if removed:
            log(f"Removed {removed} file(s) from the previous export that are no longer part of the site")
        log(f"Wrote {job.file_count} file(s) to {root}")
        log(f"Finished with {warnings} warning(s)." if warnings else "Finished with no warnings.")
    except ExportFailed as exc:
        job.status = "failed"
        log(str(exc), "error")
    except Exception as exc:  # unexpected: keep the trace in the job log
        db.session.rollback()
        job = db.session.get(ExportJob, job_id)
        job.status = "failed"
        job.log += f"ERROR {type(exc).__name__}: {exc}\n{traceback.format_exc()}"
    finally:
        job.warning_count = warnings
        job.finished_at = utcnow()
        db.session.commit()
    return job


def _read_manifest(root):
    """Relative paths written by the previous export into this folder."""
    try:
        names = json.loads((root / MANIFEST).read_text(encoding="utf-8")).get("files", [])
    except (OSError, ValueError, AttributeError):
        return set()
    return {name for name in names
            if isinstance(name, str) and name and not name.startswith("/") and ".." not in Path(name).parts}
