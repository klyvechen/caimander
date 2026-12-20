"""The worker process (SPEC 16.11): a separate program under its own system user. It makes outgoing calls only and has no
listening port. Its first job is the maintainer sync; later parts add the GitHub App's jobs. It has **no GitHub private
key**: that arrives with the pull-request job, and only this process will ever read it. The web process opens no
connection of its own except the sign-in calls to GitHub (SPEC 16.6)."""
import os
import sys
import threading
import time
import urllib.error
import urllib.request

from caimander import i18n
from caimander.hub import maintainers
from caimander.i18n import t

from . import accounts, config, db, discover, limits, log, publish, roles, submissions


class SyncError(Exception):
    """The file could not be fetched or is not valid. Carries no text of it."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None                 # the address is fixed in the settings; an answer that points elsewhere is a failure


DEADLINE = 15           # seconds for one fetch from start to end, whatever the other side does
MAX_STUCK = 3           # fetches past their deadline that are still reading; at this number no new fetch starts
_stuck = []


def _still_stuck():
    _stuck[:] = [t for t in _stuck if t.is_alive()]
    return len(_stuck)


def _get(url, timeout):
    try:
        with urllib.request.build_opener(_NoRedirect).open(url, timeout=timeout) as answer:
            if answer.status != 200:
                raise SyncError()
            return answer.read(maintainers.MAX_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError):
        raise SyncError()


def fetch(url, timeout=10, deadline=DEADLINE):
    """The parsed and validated maintainers file at `url`. At most 64 KiB is read, the whole call ends within `deadline`
    seconds (a server that sends a byte at a time cannot hold the worker), and any problem is SyncError."""
    if _still_stuck() >= MAX_STUCK:                 # the other side is hanging on to old fetches: wait for them, pile up nothing
        raise SyncError()
    box = {}

    def work():
        try:
            box["raw"] = _get(url, timeout)
        except BaseException as error:             # handed back to the caller's thread
            box["error"] = error
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(deadline)
    if thread.is_alive():
        _stuck.append(thread)
        raise SyncError()
    if "raw" not in box:
        raise SyncError()
    raw = box["raw"]
    if len(raw) > maintainers.MAX_BYTES:
        raise SyncError()
    data, problems = maintainers._parse(raw)
    if problems or maintainers.validate(data):
        raise SyncError()
    return data


class Retry:
    """After a failed sync wait 30 seconds, then 60, 120, 240 and at most 300 before the next try; a success starts over. A
    requested refresh does not wait."""
    FIRST, LAST = 30, 300

    def __init__(self):
        self.delay, self.not_before = 0, 0

    def ready(self, now):
        return now >= self.not_before

    def failed(self, now):
        self.delay = self.FIRST if not self.delay else min(self.delay * 2, self.LAST)
        self.not_before = now + self.delay

    def worked(self):
        self.delay, self.not_before = 0, 0


def sync_once(conn, cfg, now, get=fetch):
    """Fetch and apply. A failure changes nothing: the roles stay as they were until they are too old to be believed."""
    try:
        roles.apply(conn, get(cfg.maintainers_url), now)
    except SyncError:
        log.request("worker:maintainers", 502, "-")
        return False
    log.request("worker:maintainers", 200, "-")
    return True


def run_if_due(conn, cfg, now, get=fetch, retry=None):
    """None when nothing was due (or the wait after a failure is not over), else whether the sync worked."""
    asked = roles.refresh_requested(conn)
    if not roles.due(conn, now, cfg.interval) or (retry is not None and not retry.ready(now) and not asked):
        return None
    worked = sync_once(conn, cfg, now, get)
    if retry is not None:
        retry.worked() if worked else retry.failed(now)
    return worked


def main(env=None, clock=time.time, sleep=time.sleep, rounds=None):
    env = os.environ if env is None else env
    if env.get("CAIMANDER_LANG") in i18n.LANGS:
        i18n.set_lang(env["CAIMANDER_LANG"])
    try:
        cfg = config.load_worker(env)
    except config.ConfigError as error:
        print(t(error.key, name=error.name), file=sys.stderr)
        return 2
    handler = log.setup(sys.stderr)
    conn = db.connect(cfg.db_path)
    try:
        try:
            db.migrate(conn)
        except db.Unsupported:
            print(t("svc.db_no_fts5"), file=sys.stderr)
            return 2
        if cfg.app is not None:
            try:
                publish.check_key_file(cfg.app)
            except publish.KeyFileError:
                print(t("svc.config_key_file", name="HUB_APP_KEY_FILE"), file=sys.stderr)
                return 2
        count, retry, pr_retry, last_look = 0, Retry(), Retry(), 0
        api = publish.Api(cfg.app.api_url) if cfg.app is not None else None
        while rounds is None or count < rounds:
            now = int(clock())
            try:
                run_if_due(conn, cfg, now, retry=retry)
            except Exception as error:               # the loop goes on; only the class name is kept
                log.logger.error("failure", exc_info=(type(error), None, None))
            if cfg.app is not None and count % 6 == 0 and pr_retry.ready(now):      # about every 30 seconds
                try:
                    look = now - last_look >= publish.POLL_EVERY            # the open pull requests are looked at every 5 minutes
                    publish.run_once(conn, cfg.app, now, api=api, poll=look)
                    last_look = now if look else last_look
                    pr_retry.worked()
                except Exception as error:           # no key, no network, GitHub down: wait, then try again
                    pr_retry.failed(now)
                    log.logger.error("publish round failure", exc_info=(type(error), None, None))
            if cfg.workflows_dir and count % 12 == 0:           # about once a minute: the index follows the files
                try:
                    discover.run_if_changed(conn, cfg.workflows_dir, now)
                except Exception as error:
                    log.logger.error("index failure", exc_info=(type(error), None, None))
            if count and count % 720 == 0:           # about once an hour, **never in the first round after a start** (SPEC 16.19)
                try:
                    accounts.prune(conn, now)
                    if cfg.purge is not None:
                        accounts.purge(conn, cfg.purge, now)
                        accounts.expire_blocks(conn, cfg.purge, now)
                except Exception as error:
                    log.logger.error("retention failure", exc_info=(type(error), None, None))
            if count % 12 == 0:
                limits.prune(conn, now)              # about once a minute
                submissions.release_expired(conn, now)
            count += 1
            sleep(5)                                 # looks every 5 seconds: a requested refresh does not wait for the interval
    except KeyboardInterrupt:
        pass
    finally:
        conn.close()
        log.logger.removeHandler(handler)
    return 0


if __name__ == "__main__":
    sys.exit(main())
