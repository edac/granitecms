from ..extensions import db
from ..utils import utcnow
from .mixins import TimestampMixin

ROW_TOKEN = "{row}"

# Content fields that are versioned and published as a unit. Structure (slug,
# parent, navigation, collection binding) applies immediately and is not part of the snapshot.
CONTENT_FIELDS = ("title", "mode", "blocks", "source", "css", "meta", "layout_id")


class Page(TimestampMixin, db.Model):
    __tablename__ = "pages"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    slug = db.Column(db.String(255), nullable=False, default="")
    parent_id = db.Column(db.Integer, db.ForeignKey("pages.id"))
    # Full URL path with leading and trailing slash. Collection pages end in "{row}/".
    path = db.Column(db.String(500), unique=True, nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)
    show_in_nav = db.Column(db.Boolean, nullable=False, default=True)
    nav_label = db.Column(db.String(120), nullable=False, default="")

    layout_id = db.Column(db.Integer, db.ForeignKey("layouts.id", ondelete="SET NULL"))
    mode = db.Column(db.String(10), nullable=False, default="blocks")  # blocks | code
    blocks = db.Column(db.JSON, nullable=False, default=list)
    source = db.Column(db.Text, nullable=False, default="")
    css = db.Column(db.Text, nullable=False, default="")
    meta = db.Column(db.JSON, nullable=False, default=dict)  # {title, description, head}

    # Collection binding: render this page once per row of a data table.
    table_id = db.Column(db.Integer, db.ForeignKey("data_tables.id", ondelete="SET NULL"))
    slug_column = db.Column(db.String(120), nullable=False, default="")

    # Snapshot of CONTENT_FIELDS taken at publish time; NULL means never published.
    published_data = db.Column(db.JSON)
    published_at = db.Column(db.DateTime)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))

    parent = db.relationship("Page", remote_side=[id], backref=db.backref(
        "children", order_by="Page.position, Page.id"))
    layout = db.relationship("Layout")
    table = db.relationship("DataTable")
    updated_by = db.relationship("User")

    # -- content / publishing -------------------------------------------------
    def snapshot(self):
        # Normalised so a page that was never flushed (column defaults not yet
        # applied) snapshots the same as it will after a round trip.
        return {"title": self.title, "mode": self.mode or "blocks", "blocks": self.blocks or [],
                "source": self.source or "", "css": self.css or "", "meta": self.meta or {},
                "layout_id": self.layout_id}

    def restore(self, data):
        for field in CONTENT_FIELDS:
            if field in data:
                setattr(self, field, data[field])

    @property
    def is_published(self):
        return self.published_data is not None

    @property
    def has_changes(self):
        return self.is_published and self.published_data != self.snapshot()

    @property
    def status(self):
        if not self.is_published:
            return "draft"
        return "changed" if self.has_changes else "published"

    def publish(self):
        self.published_data = self.snapshot()
        self.published_at = utcnow()

    def unpublish(self):
        self.published_data = None
        self.published_at = None

    # -- structure ------------------------------------------------------------
    @property
    def is_collection(self):
        return self.table_id is not None

    @property
    def is_home(self):
        return self.parent_id is None and self.slug == ""

    def compute_path(self):
        base = self.parent.path if self.parent else "/"
        if ROW_TOKEN in base:  # children of a collection page hang off its prefix
            base = base.replace(ROW_TOKEN + "/", "")
        if self.is_collection:
            return f"{base}{ROW_TOKEN}/"
        return f"{base}{self.slug}/" if self.slug else base

    def refresh_paths(self):
        """Recompute this page's path and every descendant's."""
        self.path = self.compute_path()
        for child in self.children:
            child.refresh_paths()

    def descendants(self):
        for child in self.children:
            yield child
            yield from child.descendants()

    @property
    def depth(self):
        depth, node = 0, self.parent
        while node is not None:
            depth, node = depth + 1, node.parent
        return depth
