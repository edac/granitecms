from ..extensions import db
from .mixins import TimestampMixin


class Component(TimestampMixin, db.Model):
    """A user-defined block type: a field schema plus a Jinja template."""
    __tablename__ = "components"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(120), unique=True, nullable=False)
    description = db.Column(db.String(500), nullable=False, default="")
    # [{key, label, type, default, options}]
    fields = db.Column(db.JSON, nullable=False, default=list)
    template = db.Column(db.Text, nullable=False)
    is_container = db.Column(db.Boolean, nullable=False, default=False)

    @property
    def block_type(self):
        return f"c:{self.slug}"

    @property
    def source(self):
        return self.template

    def snapshot(self):
        return {"name": self.name, "source": self.template, "fields": self.fields}

    def restore(self, data):
        self.template = data.get("source", self.template)
        if "fields" in data:
            self.fields = data["fields"]
