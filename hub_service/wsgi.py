"""The WSGI entry for a production server: `gunicorn --bind unix:/run/hub/web.sock --workers 2 --threads 4 --timeout 30 hub_service.wsgi:application`.

The server that comes with `python3 -m hub_service` handles one connection at a time and is for the local machine and demos only
(SPEC 16.1). A production server runs several workers with timeouts, behind the reverse proxy that buffers whole requests. The service
itself keeps no state in memory, so any number of workers is safe; each request opens its own database connection."""
import os
import sys

from . import app, config, db, log

_app = None


def application(environ, start_response):
    global _app
    if _app is None:                    # built at the first request, so importing this module needs no settings
        cfg = config.load(os.environ)
        conn = db.connect(cfg.db_path)
        try:
            db.migrate(conn)
        finally:
            conn.close()
        log.setup(sys.stderr)
        _app = app.make_app(cfg)
    return _app(environ, start_response)
