"""Starter content so a fresh install has something to look at and edit."""
import secrets

from ..extensions import db
from ..models import Component, DataRow, DataTable, Layout, Page, Partial, Stylesheet, Theme
from . import defaults


def bid():
    return "b_" + secrets.token_hex(4)


def block(kind, children=None, **props):
    data = {"id": bid(), "type": kind, "props": props}
    if children is not None:
        data["children"] = children
    return data


def create_default_theme(name="Granite", slug="granite", active=True):
    theme = Theme(name=name, slug=slug, description="Clean default theme.",
                  tokens=[dict(t) for t in defaults.DEFAULT_TOKENS], is_active=active)
    theme.layouts = [
        Layout(name="Default", source=defaults.DEFAULT_LAYOUT, is_default=True),
        Layout(name="Blank", source=defaults.BLANK_LAYOUT),
    ]
    theme.partials = [
        Partial(name="header", source=defaults.DEFAULT_HEADER),
        Partial(name="footer", source=defaults.DEFAULT_FOOTER),
    ]
    theme.stylesheets = [Stylesheet(name="Theme", css=defaults.DEFAULT_STYLESHEET, position=0)]
    db.session.add(theme)
    db.session.flush()
    return theme


def seed():
    """Idempotent: only fills an empty site."""
    theme = Theme.query.first() or create_default_theme()
    if Page.query.first() is not None:
        return False
    layout = theme.default_layout

    team = DataTable(name="Team", slug="team", description="People shown on the Team page.", columns=[
        {"key": "name", "label": "Name", "type": "text", "required": True, "options": []},
        {"key": "role", "label": "Role", "type": "text", "required": False, "options": []},
        {"key": "department", "label": "Department", "type": "select", "required": False,
         "options": ["Engineering", "Design", "Operations"]},
        {"key": "email", "label": "Email", "type": "email", "required": False, "options": []},
        {"key": "bio", "label": "Bio", "type": "longtext", "required": False, "options": []},
        {"key": "joined", "label": "Joined", "type": "date", "required": False, "options": []},
    ])
    people = [
        ("Avery Stone", "Head of Engineering", "Engineering", "avery@example.com", "2019-03-04",
         "Avery leads the platform team and has a soft spot for well-named variables."),
        ("Jordan Reyes", "Product Designer", "Design", "jordan@example.com", "2021-09-13",
         "Jordan turns rough ideas into interfaces people enjoy using."),
        ("Sam Okafor", "Operations Manager", "Operations", "sam@example.com", "2020-01-20",
         "Sam keeps everything running, usually before anyone notices it stopped."),
    ]
    for index, (name, role, dept, email, joined, bio) in enumerate(people):
        team.rows.append(DataRow(position=index, data={
            "name": name, "role": role, "department": dept, "email": email, "joined": joined, "bio": bio}))
    db.session.add(team)

    db.session.add(Component(
        name="Callout", slug="callout", description="Highlighted note with a title.",
        fields=[
            {"key": "title", "label": "Title", "type": "text", "default": "Good to know"},
            {"key": "body", "label": "Body", "type": "textarea", "default": "Something the reader should not miss."},
            {"key": "tone", "label": "Tone", "type": "select", "default": "info",
             "options": [{"value": "info", "label": "Info"}, {"value": "warning", "label": "Warning"}]},
        ],
        template=('<aside class="callout callout-{{ tone }}" style="border-left:4px solid '
                  "{{ '#b45309' if tone == 'warning' else 'var(--color-primary)' }};"
                  'background:var(--color-surface);padding:1rem 1.25rem;border-radius:var(--radius);margin-bottom:1.1em">\n'
                  "  <strong>{{ title }}</strong>\n  <p style=\"margin:.3em 0 0\">{{ body }}</p>\n</aside>\n")))
    db.session.flush()

    home = Page(title="Home", slug="", path="/", position=0, layout_id=layout.id, nav_label="Home", blocks=[
        block("hero", eyebrow="Welcome", title="Build pages without waiting on a deploy",
              subtitle="This site is managed in GraniteCMS. Edit this page, change the theme, "
                       "or export everything as static files.",
              button_label="Meet the team", button_url="/team/", button2_label="About", button2_url="/about/"),
        block("section", [
            block("heading", text="What you can do", level="h2"),
            block("columns", [
                block("card", title="Compose with blocks",
                      text="Sections, columns, cards and more, with a live preview beside the editor."),
                block("card", title="Drop into code",
                      text="Any page, layout or component can be edited as HTML, CSS and Jinja."),
                block("card", title="Drive pages from data",
                      text="Small tables act as a database and can generate a page per row."),
            ], columns="3", valign="stretch"),
        ]),
    ])
    about = Page(title="About", slug="about", position=1, layout_id=layout.id, parent=home, blocks=[
        block("section", [
            block("heading", text="About", level="h1"),
            block("richtext", html="<p>Replace this text with a few words about your organisation.</p>"),
            block("c:callout", title="Tip", body="This callout is a custom component. "
                                                 "Create your own under Components.", tone="info"),
        ], width="narrow"),
    ])
    team_page = Page(title="Team", slug="team", position=2, layout_id=layout.id, parent=home, blocks=[
        block("section", [
            block("heading", text="Team", level="h1"),
            block("richtext", html="<p>These cards come from the <strong>Team</strong> data table.</p>"),
            block("datalist", table="team", display="cards", columns="name,role,department", per_row="3",
                  link_rows=True, sort_by="name"),
        ]),
    ])
    member = Page(title="{{ row.name }}", slug="member", position=0, layout_id=layout.id, parent=team_page,
                  show_in_nav=False, table_id=team.id, slug_column="name",
                  meta={"description": "{{ row.role }} at {{ site.name }}"}, blocks=[
        block("section", [
            block("richtext", html='<p><a href="/team/">← All team members</a></p>'),
            block("heading", text="{{ row.name }}", level="h1"),
            block("richtext", html='<p><strong>{{ row.role }}</strong> · {{ row.department }}</p>'
                                   "<p>{{ row.bio }}</p>"),
            block("button", label="Email {{ row.name.split(' ')[0] }}", url="mailto:{{ row.email }}",
                  style="outline"),
        ], width="narrow"),
    ])
    for page in (home, about, team_page, member):
        page.path = page.compute_path()
        page.publish()
    db.session.add_all([home, about, team_page, member])
    db.session.commit()
    return True
