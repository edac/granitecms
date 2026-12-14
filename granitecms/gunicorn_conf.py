"""gunicorn settings, used by `granitecms serve` (gunicorn -c python:granitecms.gunicorn_conf)."""
import os

bind = os.environ.get("GRANITE_BIND", "127.0.0.1:8000")
workers = int(os.environ.get("GRANITE_WORKERS", "3"))
threads = int(os.environ.get("GRANITE_THREADS", "4"))
worker_class = "gthread"
timeout = 120
accesslog = "-"
errorlog = "-"
