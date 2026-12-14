from ..extensions import db
from ..utils import utcnow


class Revision(db.Model):
    __tablename__ = "revisions"
    __table_args__ = (db.Index("ix_revisions_entity", "entity_type", "entity_id"),)

    id = db.Column(db.Integer, primary_key=True)
    entity_type = db.Column(db.String(40), nullable=False)
    entity_id = db.Column(db.Integer, nullable=False)
    snapshot = db.Column(db.JSON, nullable=False)
    label = db.Column(db.String(120), nullable=False, default="")
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    user = db.relationship("User")
