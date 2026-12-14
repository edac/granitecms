from ..extensions import db

SETTING_DEFAULTS = {
    "site_name": "My Site",
    "site_tagline": "",
    "base_url": "",
    # root: /about/   relative: ../about/   absolute: https://example.com/about/
    "link_style": "root",
    # all | referenced
    "export_media": "all",
    # Absolute folder the static site is written into; blank uses EXPORT_DIR.
    "export_dir": "",
    # normal: straight after the content.  bottom: pushed to the bottom of the window when the
    # page is short.  sticky: always visible at the bottom of the window.
    "footer_mode": "normal",
    # Edited on the Header screen: logo is a Media file name, blank for none.
    "header": {"logo": "", "logo_height": 36, "show_title": True},
    # Edited on the Footer screen: {"logos": [{"image", "alt", "url"}], "links": [{"label", "url"}],
    # "text": "one paragraph per line", "logo_height": px}
    "footer": {"logos": [], "links": [], "text": "", "logo_height": 48, "logo_gap": 32, "logo_align": "left"},
    # Export the whole site whenever a page is published or unpublished.
    "export_on_publish": True,
}


class Setting(db.Model):
    __tablename__ = "settings"

    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.JSON)


def get_setting(key, default=None):
    row = db.session.get(Setting, key)
    if row is not None:
        return row.value
    return SETTING_DEFAULTS.get(key, default)


def set_setting(key, value):
    row = db.session.get(Setting, key)
    if row is None:
        db.session.add(Setting(key=key, value=value))
    else:
        row.value = value


def all_settings():
    values = dict(SETTING_DEFAULTS)
    values.update({row.key: row.value for row in Setting.query.all()})
    return values
