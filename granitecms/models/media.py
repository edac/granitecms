from ..extensions import db
from ..utils import utcnow


class Media(db.Model):
    __tablename__ = "media"

    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), unique=True, nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    mime = db.Column(db.String(120), nullable=False, default="application/octet-stream")
    size = db.Column(db.Integer, nullable=False, default=0)
    alt = db.Column(db.String(500), nullable=False, default="")
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    @property
    def url(self):
        return f"/media/{self.filename}"

    @property
    def is_image(self):
        return self.mime.startswith("image/")

    def to_dict(self):
        return {"id": self.id, "filename": self.filename, "name": self.original_name,
                "url": self.url, "mime": self.mime, "size": self.size, "alt": self.alt,
                "is_image": self.is_image}
