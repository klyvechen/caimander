"""The WSGI entry for a production server: `gunicorn --bind unix:/run/hub-web/web.sock --workers 2 --threads 4 --timeout 30 hub_service.wsgi:application`.

The server that comes with `python3 -m hub_service` handles one connection at a time and is for the local machine and demos only
(SPEC 16.1). A production server runs several workers with timeouts, behind the reverse proxy that buffers whole requests. The service
itself keeps no state in memory, so any number of workers is safe; each request opens its own database connection.

The settings are read **when this module is imported** (a worker's start), not at the first request: a wrong setting stops the worker
at start, so the unit shows as failed instead of answering every request with an error."""
import os
import sys

from . import app, config, db, log


def _build(environ):
    cfg = config.load(environ)
    conn = db.connect(cfg.db_path)
    try:
        db.migrate(conn)
    finally:
        conn.close()
    log.setup(sys.stderr)
    return app.make_app(cfg)


application = _build(os.environ)
