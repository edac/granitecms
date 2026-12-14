from ..extensions import db


class LoginAttempt(db.Model):
    """One failed sign-in, kept briefly so repeated guessing can be slowed down."""
    __tablename__ = "login_attempts"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), nullable=False, index=True)
    address = db.Column(db.String(45), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, index=True)
