from ..extensions import db
from .mixins import TimestampMixin

COLUMN_TYPES = [
    ("text", "Text"),
    ("longtext", "Long text"),
    ("richtext", "Formatted text"),
    ("number", "Number"),
    ("boolean", "Yes / No"),
    ("date", "Date"),
    ("url", "URL"),
    ("email", "Email"),
    ("select", "Select"),
    ("media", "Media"),
    ("gallery", "Image gallery"),
]


class DataTable(TimestampMixin, db.Model):
    __tablename__ = "data_tables"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(120), unique=True, nullable=False)
    description = db.Column(db.String(500), nullable=False, default="")
    # [{key, label, type, required, options}]
    columns = db.Column(db.JSON, nullable=False, default=list)

    rows = db.relationship("DataRow", backref="table", cascade="all, delete-orphan",
                           order_by="DataRow.position, DataRow.id", lazy="selectin")

    @property
    def column_keys(self):
        return [c["key"] for c in self.columns or []]


class DataRow(db.Model):
    __tablename__ = "data_rows"

    id = db.Column(db.Integer, primary_key=True)
    table_id = db.Column(db.Integer, db.ForeignKey("data_tables.id"), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False, default=0)
    data = db.Column(db.JSON, nullable=False, default=dict)
