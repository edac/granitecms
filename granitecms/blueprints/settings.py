from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..models import all_settings, set_setting
from ..services.defaults import FOOTER_MODES
from ..services.exporter import check_export_dir

bp = Blueprint("settings", __name__, url_prefix="/settings")


@bp.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        form = request.form
        base_url = form.get("base_url", "").strip().rstrip("/")
        if base_url and not base_url.startswith(("http://", "https://")):
            flash("The base URL has to start with http:// or https://.", "error")
            return redirect(url_for("settings.index"))
        export_dir = form.get("export_dir", "").strip()
        if export_dir:
            problem = check_export_dir(export_dir)
            if problem:
                flash(problem, "error")
                return redirect(url_for("settings.index"))
        set_setting("site_name", form.get("site_name", "").strip()[:120] or "My Site")
        set_setting("site_tagline", form.get("site_tagline", "").strip()[:200])
        set_setting("base_url", base_url)
        set_setting("link_style", form.get("link_style") if form.get("link_style") in
                    ("root", "relative", "absolute") else "root")
        set_setting("export_media", "referenced" if form.get("export_media") == "referenced" else "all")
        set_setting("export_dir", export_dir)
        set_setting("footer_mode", form.get("footer_mode") if form.get("footer_mode") in FOOTER_MODES else "normal")
        set_setting("export_on_publish", form.get("export_on_publish") == "1")
        db.session.commit()
        flash("Settings saved.", "success")
        return redirect(url_for("settings.index"))
    return render_template("admin/settings.html", settings=all_settings(), footer_modes=FOOTER_MODES,
                           default_export_dir=current_app.config["EXPORT_DIR"])
