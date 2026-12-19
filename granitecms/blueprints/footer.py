"""Form-based editing of the site footer: logos, links and text, without touching theme code."""
from flask import Blueprint, jsonify, render_template, request

from ..extensions import db
from ..models import Media, Partial, Theme, get_setting, set_setting
from ..services import defaults, revisions, social
from ..services.renderer import footer_content

bp = Blueprint("footer", __name__, url_prefix="/footer")

MAX_ITEMS = 40


def error(message, code=400):
    return jsonify(error=message), code


def clean_url(value):
    """Blank, or a link people can safely click. Returns None when it is neither."""
    value = str(value or "").strip()[:500]
    if not value:
        return ""
    if value.startswith(("http://", "https://", "mailto:", "tel:", "/", "#")):
        return value
    if "." in value and " " not in value and ":" not in value:
        return "https://" + value  # "example.org" typed without the scheme
    return None


def theme_footer(theme):
    """The partial named "footer" that this theme renders: its own, else the shared one."""
    if theme is None:
        return None
    return (Partial.query.filter_by(theme_id=theme.id, name="footer").first()
            or Partial.query.filter_by(theme_id=None, name="footer").first())


def shows_footer_content(partial):
    return partial is not None and "site.footer" in partial.source


def is_untouched(partial):
    return partial is not None and partial.source.strip() in {f.strip() for f in defaults.UNTOUCHED_FOOTERS}


def shows_social(partial):
    return partial is not None and "site.footer.social" in partial.source


def upgrade_untouched_footers():
    """Swap footers nobody has edited for the version that shows this screen's content."""
    changed = 0
    for partial in Partial.query.filter_by(name="footer").all():
        if is_untouched(partial):
            revisions.record("partial", partial)
            partial.source = defaults.DEFAULT_FOOTER
            revisions.record("partial", partial, label="Updated for the Footer screen")
            changed += 1
    return changed


def social_state(stored, place):
    """What the Header and Footer screens edit: the shared addresses and this place's look."""
    data = social.content(stored)
    return {**data[place], "profiles": data["profiles"]}


def state():
    theme = Theme.active()
    partial = theme_footer(theme)
    stored = get_setting("footer") or {}
    content = footer_content(stored)
    known = {m.filename for m in Media.query.all()}
    return {
        "logos": [{"image": l["image"], "alt": l.get("alt", ""), "url": l.get("url", ""),
                   "missing": "/" not in l["image"] and l["image"] not in known} for l in content["logos"]],
        "links": [{"label": l["label"], "url": l["url"]} for l in content["links"]],
        "text": str(stored.get("text") or ""),
        "logo_height": content["logo_height"], "logo_gap": content["logo_gap"],
        "logo_align": content["logo_align"],
        "social": social_state(get_setting("social"), "footer"),
    }, theme, partial


@bp.route("/")
def index():
    data, theme, partial = state()
    untouched = is_untouched(partial)
    return render_template("admin/footer.html", data=data, theme=theme, partial=partial,
                           connected=shows_footer_content(partial) or untouched,
                           social_connected=shows_social(partial) or untouched, social=social,
                           alignments=defaults.FOOTER_LOGO_ALIGN)


@bp.route("/save", methods=["POST"])
def save():
    body = request.get_json(silent=True) or {}
    logos, links = [], []
    for item in (body.get("logos") or [])[:MAX_ITEMS]:
        image = str((item or {}).get("image") or "").strip()[:300]
        if not image:
            continue
        url = clean_url(item.get("url"))
        alt = str(item.get("alt") or "").strip()[:200]
        if url is None:
            return error(f"The link for the logo “{alt or image}” is not a web address. "
                         "Use one that starts with https://, or leave it blank.")
        logos.append({"image": image, "alt": alt, "url": url})
    for item in (body.get("links") or [])[:MAX_ITEMS]:
        label = str((item or {}).get("label") or "").strip()[:120]
        raw = str((item or {}).get("url") or "").strip()
        if not label and not raw:
            continue
        url = clean_url(raw)
        if not label or not url:
            return error(f"The footer link “{label or raw}” needs both a label and a web address "
                         "(https://…, /a-page/ or mailto:…).")
        links.append({"label": label, "url": url})
    try:
        height = int(body.get("logo_height") or 48)
    except (TypeError, ValueError):
        return error("The logo height has to be a number of pixels.")
    if not 16 <= height <= 200:
        return error("The logo height has to be between 16 and 200 pixels.")
    try:
        gap = int(32 if body.get("logo_gap") in (None, "") else body.get("logo_gap"))
    except (TypeError, ValueError):
        return error("The space between logos has to be a number of pixels.")
    if not 0 <= gap <= 200:
        return error("The space between logos has to be between 0 and 200 pixels.")
    align = body.get("logo_align") or "left"
    if align not in defaults.FOOTER_LOGO_ALIGN:
        return error("Choose one of the listed logo alignments.")
    icons, problem = social.cleaned(body.get("social"), "footer", get_setting("social"))
    if problem:
        return error(problem)
    set_setting("social", icons)
    set_setting("footer", {"logos": logos, "links": links, "text": str(body.get("text") or "").strip()[:2000],
                           "logo_height": height, "logo_gap": gap, "logo_align": align})
    upgraded = upgrade_untouched_footers()
    db.session.commit()
    data, theme, partial = state()
    return jsonify(ok=True, data=data, connected=shows_footer_content(partial),
                   social_connected=shows_social(partial), upgraded=upgraded)


@bp.route("/connect", methods=["POST"])
def connect():
    """Replace the active theme's customised footer partial with the standard one. Undoable from its history."""
    theme = Theme.active()
    partial = theme_footer(theme)
    if theme is None:
        return error("There is no theme yet. Create one first.")
    if partial is None:
        partial = Partial(theme_id=theme.id, name="footer", source=defaults.DEFAULT_FOOTER)
        db.session.add(partial)
        db.session.flush()
    else:
        revisions.record("partial", partial)
        partial.source = defaults.DEFAULT_FOOTER
    revisions.record("partial", partial, label="Replaced with the standard footer")
    db.session.commit()
    return jsonify(ok=True)
