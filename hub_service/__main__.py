"""python3 -m hub_service: migrate the database and serve on the local machine only (plan rule 7)."""
import os
import sys
import socketserver
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from caimander import i18n
from caimander.i18n import t

from . import app, config, db, log


class Quiet(WSGIRequestHandler):
    timeout = 10                        # seconds a connection may stay silent: a half-open one does not hold the server for ever

    def log_message(self, *args):       # the stock line holds the client address: the service's own log line is the only one
        pass


class Server(WSGIServer):
    def server_bind(self):
        # The stock one asks the name service for this machine's name (a lookup at start); the name is not needed here.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[0], self.server_address[1]
        self.setup_environ()

    def handle_error(self, request, client_address):
        # The stock one prints the client address and a traceback to stderr. Only the class name goes to the one logger.
        kind = sys.exc_info()[0]
        log.logger.error("failure", exc_info=(kind, None, None) if kind else None)


def notes(cfg):
    """Reminders for the start-up: with sign-in on and no proxy header every visitor is the connection address."""
    return [t("svc.no_proxy_header")] if cfg.sign_in and not cfg.proxy_header else []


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
    except db.Unsupported:
        print(t("svc.db_no_fts5"), file=sys.stderr)
        return 2
    finally:
        conn.close()
    log.setup(sys.stderr)
    for note in notes(cfg):
        print(note, file=sys.stderr)
    with make_server(cfg.host, cfg.port, app.make_app(cfg), server_class=Server, handler_class=Quiet) as server:
        print(t("svc.listening", host=cfg.host, port=server.server_port), file=sys.stderr)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
