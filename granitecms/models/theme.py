from ..extensions import db
from .mixins import TimestampMixin


class Theme(TimestampMixin, db.Model):
    __tablename__ = "themes"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(120), unique=True, nullable=False)
    description = db.Column(db.String(500), nullable=False, default="")
    # Ordered list of design tokens: {name, label, type, value} -> CSS variable --name
    tokens = db.Column(db.JSON, nullable=False, default=list)
    is_active = db.Column(db.Boolean, nullable=False, default=False)

    layouts = db.relationship("Layout", backref="theme", cascade="all, delete-orphan",
                              order_by="Layout.name")
    partials = db.relationship("Partial", backref="theme", cascade="all, delete-orphan",
                               order_by="Partial.name")
    stylesheets = db.relationship("Stylesheet", backref="theme", cascade="all, delete-orphan",
                                  order_by="Stylesheet.position")

    @classmethod
    def active(cls):
        return cls.query.filter_by(is_active=True).first() or cls.query.order_by(cls.id).first()

    @property
    def default_layout(self):
        for layout in self.layouts:
            if layout.is_default:
                return layout
        return self.layouts[0] if self.layouts else None


class Layout(TimestampMixin, db.Model):
    """A full HTML document (Jinja) that wraps page content via {{ content }}."""
    __tablename__ = "layouts"
    __table_args__ = (db.UniqueConstraint("theme_id", "name"),)

    id = db.Column(db.Integer, primary_key=True)
    theme_id = db.Column(db.Integer, db.ForeignKey("themes.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    source = db.Column(db.Text, nullable=False)
    is_default = db.Column(db.Boolean, nullable=False, default=False)

    def snapshot(self):
        return {"name": self.name, "source": self.source}

    def restore(self, data):
        self.source = data.get("source", self.source)


class Partial(TimestampMixin, db.Model):
    """Reusable Jinja snippet. theme_id NULL means available to every theme."""
    __tablename__ = "partials"
    __table_args__ = (db.UniqueConstraint("theme_id", "name"),)

    id = db.Column(db.Integer, primary_key=True)
    theme_id = db.Column(db.Integer, db.ForeignKey("themes.id"))
    name = db.Column(db.String(120), nullable=False)
    source = db.Column(db.Text, nullable=False)

    def snapshot(self):
        return {"name": self.name, "source": self.source}

    def restore(self, data):
        self.source = data.get("source", self.source)


class Stylesheet(TimestampMixin, db.Model):
    """CSS source. theme_id NULL means it applies to every theme."""
    __tablename__ = "stylesheets"

    id = db.Column(db.Integer, primary_key=True)
    theme_id = db.Column(db.Integer, db.ForeignKey("themes.id"))
    name = db.Column(db.String(120), nullable=False)
    css = db.Column(db.Text, nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)
    enabled = db.Column(db.Boolean, nullable=False, default=True)

    @property
    def source(self):
        return self.css

    def snapshot(self):
        return {"name": self.name, "source": self.css}

    def restore(self, data):
        self.css = data.get("source", self.css)
