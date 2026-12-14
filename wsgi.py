from granitecms import create_app
from granitecms.security import INSECURE_KEYS

app = create_app()

if app.config["SECRET_KEY"] in INSECURE_KEYS or len(app.config["SECRET_KEY"]) < 16:
    raise RuntimeError(
        "SECRET_KEY is missing, too short or still the example value. Set a long random value in .env, "
        "for example the output of: python3 -c 'import secrets; print(secrets.token_hex(32))'")
