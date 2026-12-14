import click
from flask.cli import with_appcontext

from .extensions import db
from .models import User


def register_cli(app):
    @app.cli.command("init-db")
    @with_appcontext
    def init_db():
        """Create all tables (use `flask db upgrade` when migrations are in play)."""
        db.create_all()
        click.echo("Database tables created.")

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.option("--email", prompt=True, default="")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    @with_appcontext
    def create_admin(username, email, password):
        """Create (or reset) an administrator account."""
        from .security import password_problem
        problem = password_problem(password, username)
        if problem:
            raise click.ClickException(problem)
        user = User.query.filter_by(username=username).first()
        if user is None:
            user = User(username=username)
            db.session.add(user)
        user.email, user.role, user.active = email, "admin", True
        user.set_password(password)
        db.session.commit()
        click.echo(f"Admin “{username}” is ready.")

    @app.cli.command("seed")
    @with_appcontext
    def seed_command():
        """Add the default theme and sample content to an empty site."""
        from .services.seed import seed
        click.echo("Sample content created." if seed() else "Site already has pages; nothing changed.")

    @app.cli.command("export")
    @with_appcontext
    def export_command():
        """Export the published site to static files."""
        from .models import ExportJob
        from .services.exporter import run_export
        job = ExportJob(status="queued")
        db.session.add(job)
        db.session.commit()
        job = run_export(job.id)
        click.echo(job.log.rstrip())
        if job.status != "done":
            raise SystemExit(1)
