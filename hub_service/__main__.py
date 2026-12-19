"""python3 -m hub_service: migrate the database and serve on the local machine only (plan rule 7)."""
import os
import sys
from wsgiref.simple_server import WSGIRequestHandler, make_server

from caimander import i18n
from caimander.i18n import t

from . import app, config, db, log


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):       # the stock line holds the client address: the service's own log line is the only one
        pass


def main(env=None):
    env = os.environ if env is None else env
    if env.get("CAIMANDER_LANG") in i18n.LANGS:
        i18n.set_lang(env["CAIMANDER_LANG"])
    try:
        cfg = config.load(env)
    except config.ConfigError as error:
        print(t(error.key, name=error.name), file=sys.stderr)
        return 2
    conn = db.connect(cfg.db_path)
    try:
        db.migrate(conn)
    except db.TooNew:
        print(t("svc.db_too_new"), file=sys.stderr)
        return 2
    finally:
        conn.close()
    log.setup(sys.stderr)
    with make_server(cfg.host, cfg.port, app.make_app(cfg), handler_class=Quiet) as server:
        print(t("svc.listening", host=cfg.host, port=server.server_port), file=sys.stderr)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
