from flask_login import current_user

from ..extensions import db
from ..models import Revision

MAX_REVISIONS = 50


def history(entity_type, entity_id):
    return (Revision.query.filter_by(entity_type=entity_type, entity_id=entity_id)
            .order_by(Revision.id.desc()).all())


def record(entity_type, entity, label=""):
    """Snapshot ``entity`` (needs .id and .snapshot()). Skips unchanged content."""
    snapshot = entity.snapshot()
    latest = (Revision.query.filter_by(entity_type=entity_type, entity_id=entity.id)
              .order_by(Revision.id.desc()).first())
    if latest is not None and latest.snapshot == snapshot:
        if label and not latest.label:
            latest.label = label
        return latest
    user_id = current_user.id if getattr(current_user, "is_authenticated", False) else None
    revision = Revision(entity_type=entity_type, entity_id=entity.id, snapshot=snapshot,
                        label=label, user_id=user_id)
    db.session.add(revision)
    db.session.flush()
    stale = (Revision.query.filter_by(entity_type=entity_type, entity_id=entity.id)
             .order_by(Revision.id.desc()).offset(MAX_REVISIONS).all())
    for old in stale:
        db.session.delete(old)
    return revision


def forget(entity_type, entity_id):
    Revision.query.filter_by(entity_type=entity_type, entity_id=entity_id).delete()
