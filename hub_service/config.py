"""Settings from environment variables (SPEC 16.1). No secret is in the repository; a message names the variable, never the value."""
import ipaddress
import os
import re
import urllib.parse

OAUTH = ("HUB_OAUTH_CLIENT_ID", "HUB_OAUTH_CLIENT_SECRET", "HUB_OAUTH_REDIRECT")
NAMES = ("HUB_DB_PATH", "HUB_HOST", "HUB_PORT", "HUB_ADDRESS_KEY", "HUB_ID_HASH_KEY", "HUB_APPENDER_SOCKET", "HUB_PROXY_HEADER") + OAUTH + ("HUB_GITHUB_URL", "HUB_GITHUB_API_URL")
MIN_KEY = 32


class ConfigError(Exception):
    """key is an i18n key, name the variable it is about."""
    def __init__(self, key, name):
        super().__init__(name)
        self.key, self.name = key, name


class Config:
    def __init__(self, db_path, host, port, address_key, proxy_header=None, oauth=(None, None, None),
                 github_url="https://github.com", github_api_url="https://api.github.com", id_hash_key=None, appender_socket=None,
                 min_account_days=7, site_url=None):
        self.db_path, self.host, self.port, self.address_key, self.proxy_header = db_path, host, port, address_key, proxy_header
        self.id_hash_key, self.appender_socket, self.min_account_days = id_hash_key, appender_socket, min_account_days
        self.site_url = site_url        # where the static hub site is (links to a workflow's page, back to the hub), or None: then those links are left out
        self.oauth_client_id, self.oauth_client_secret, self.oauth_redirect = oauth
        self.github_url, self.github_api_url = github_url, github_api_url
        parts = urllib.parse.urlsplit(self.oauth_redirect or "")
        self.origin = "%s://%s" % (parts.scheme, parts.netloc) if self.oauth_redirect else None   # what `Origin` must be

    @property
    def sign_in(self):
        return self.oauth_redirect is not None


def _loopback(host):
    if host == "localhost":
        return "127.0.0.1"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None
    return host if address.version == 4 and address.is_loopback else None      # the local server speaks IPv4 only


def _address(name, value):
    """An http or https address in its one plain form: lower-case host, no default port, no user name, no query or fragment.
    The redirect address must match the browser's `Origin` letter for letter, so it is written the way a browser writes it.
    Plain http is only for this machine (a test, the local demo): GitHub itself is always https."""
    parts = urllib.parse.urlsplit(value)
    try:
        host, port = parts.hostname, parts.port
    except ValueError:
        raise ConfigError("svc.config_url", name)
    if (parts.scheme not in ("http", "https") or not host or "@" in parts.netloc or parts.query or parts.fragment
            or value != value.strip() or not value.isascii()):
        raise ConfigError("svc.config_url", name)
    if parts.scheme == "http" and _loopback(host) is None:
        raise ConfigError("svc.config_url", name)
    if ":" in host:
        host = "[%s]" % host
    if port is not None and port != {"http": 80, "https": 443}[parts.scheme]:
        host = "%s:%d" % (host, port)
    path = parts.path if name == "HUB_OAUTH_REDIRECT" else parts.path.rstrip("/")
    return "%s://%s%s" % (parts.scheme, host, path)


def load(env):
    path = env.get("HUB_DB_PATH", "")
    if not path:
        raise ConfigError("svc.config_missing", "HUB_DB_PATH")
    key = env.get("HUB_ADDRESS_KEY", "")
    if len(key) < MIN_KEY:
        raise ConfigError("svc.config_key", "HUB_ADDRESS_KEY")
    # Plan rule 7: no public address before the launch checklist (S14). Only the local machine is accepted here.
    host = _loopback(env.get("HUB_HOST", "127.0.0.1"))
    if host is None:
        raise ConfigError("svc.config_bind", "HUB_HOST")
    port = env.get("HUB_PORT", "8765")
    if not port.isascii() or not port.isdigit() or not 1024 <= int(port) <= 65535:
        raise ConfigError("svc.config_port", "HUB_PORT")
    header = env.get("HUB_PROXY_HEADER", "")
    if header and not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,63}", header):
        raise ConfigError("svc.config_header", "HUB_PROXY_HEADER")
    oauth = [env.get(n, "") for n in OAUTH]
    if any(oauth):                                  # sign-in is all or nothing
        for name, value in zip(OAUTH, oauth):
            if not value:
                raise ConfigError("svc.config_missing", name)
    urls = {}
    for name, default in (("HUB_OAUTH_REDIRECT", None), ("HUB_GITHUB_URL", "https://github.com"), ("HUB_GITHUB_API_URL", "https://api.github.com")):
        value = env.get(name) or default
        if value is not None:
            urls[name] = _address(name, value)
    if "HUB_OAUTH_REDIRECT" in urls:
        oauth[2] = urls["HUB_OAUTH_REDIRECT"]
    id_key = env.get("HUB_ID_HASH_KEY", "")
    if (any(oauth) or id_key) and len(id_key) < MIN_KEY:             # blocks need it, and sign-in checks blocks
        raise ConfigError("svc.config_key", "HUB_ID_HASH_KEY")
    if id_key and id_key == key:
        raise ConfigError("svc.config_same", "HUB_ID_HASH_KEY")       # the address key may be rotated; this one never
    sock = env.get("HUB_APPENDER_SOCKET", "")
    if sock and not os.path.isabs(sock):
        raise ConfigError("svc.config_path", "HUB_APPENDER_SOCKET")
    days = env.get("HUB_MIN_ACCOUNT_DAYS", "7")
    if not days.isascii() or not days.isdigit() or not 0 <= int(days) <= 3650:
        raise ConfigError("svc.config_seconds_days", "HUB_MIN_ACCOUNT_DAYS")
    site = env.get("HUB_SITE_URL", "")
    return Config(path, host, int(port), key, header or None, tuple(v or None for v in oauth), urls["HUB_GITHUB_URL"], urls["HUB_GITHUB_API_URL"],
                  id_key or None, sock or None, int(days), _address("HUB_SITE_URL", site) if site else None)


MAX_INTERVAL = 600              # a copy is believed 15 minutes (roles.MAX_AGE): one missed sync must not use it all up


class WorkerConfig:
    def __init__(self, db_path, maintainers_url, interval, app=None, workflows_dir=None, purge=None):
        self.db_path, self.maintainers_url, self.interval, self.app = db_path, maintainers_url, interval, app
        self.purge = purge                          # PurgeConfig: what the deletion of inactive accounts needs (SPEC 16.19), or None
        self.workflows_dir = workflows_dir          # the `workflows/` folder the pages are built from; the search index is built from it


class PurgeConfig:
    """The two settings the worker's deletion of inactive accounts needs: the key of the id hashes and the appender's socket."""
    def __init__(self, id_hash_key, appender_socket):
        self.id_hash_key, self.appender_socket = id_hash_key, appender_socket


class AppConfig:
    """The GitHub App's settings for the pull-request job: the API address, the App's number, the path of the key file (only the
    worker's settings hold it), the repository, the bot account's fork, the branch the pull request is for."""
    def __init__(self, api_url, app_id, key_file, repo, fork, base_branch, appender_socket=None, bot_user_id=0, id_hash_key=None, openssl="/usr/bin/openssl"):
        self.api_url, self.app_id, self.key_file, self.repo, self.fork, self.base_branch = api_url, app_id, key_file, repo, fork, base_branch
        self.appender_socket = appender_socket          # where a `revoke` is sent when the worker stops an approval (SPEC 16.13)
        self.bot_user_id = bot_user_id                  # the numeric id of the bot account: a pull request is ours only when it is by this id
        self.id_hash_key = id_hash_key                  # to tell whether a submitter is blocked
        self.openssl = openssl                          # the signing tool, by its absolute path


APP_NAMES = ("HUB_APP_ID", "HUB_APP_KEY_FILE", "HUB_REPO", "HUB_FORK", "HUB_BOT_USER_ID")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,60}")


def _socket(env):
    value = env.get("HUB_APPENDER_SOCKET", "")
    if not value:
        raise ConfigError("svc.config_missing", "HUB_APPENDER_SOCKET")        # without the record the worker cannot take an approval back
    if not os.path.isabs(value):
        raise ConfigError("svc.config_path", "HUB_APPENDER_SOCKET")
    return value


def _load_app(env):
    """None when none of the four App settings is given (the worker then only syncs the maintainers); all of them or an error."""
    if not any(env.get(name) for name in APP_NAMES):
        return None
    for name in APP_NAMES:
        if not env.get(name):
            raise ConfigError("svc.config_missing", name)
    app_id, key_file = env["HUB_APP_ID"], env["HUB_APP_KEY_FILE"]
    if not app_id.isascii() or not app_id.isdigit() or not 0 < int(app_id) < 10 ** 12:
        raise ConfigError("svc.config_number", "HUB_APP_ID")
    if not os.path.isabs(key_file):
        raise ConfigError("svc.config_path", "HUB_APP_KEY_FILE")
    for name in ("HUB_REPO", "HUB_FORK"):
        if not REPO.fullmatch(env[name]) or any(part in (".", "..") for part in env[name].split("/")):
            raise ConfigError("svc.config_repo", name)
    bot = env["HUB_BOT_USER_ID"]
    if not bot.isascii() or not bot.isdigit() or not 0 < int(bot) < 10 ** 12:
        raise ConfigError("svc.config_number", "HUB_BOT_USER_ID")
    id_key = env.get("HUB_ID_HASH_KEY", "")
    if len(id_key) < 32:
        raise ConfigError("svc.config_key", "HUB_ID_HASH_KEY")          # without it nobody can be told to be blocked: the job does not start
    openssl = env.get("HUB_OPENSSL") or "/usr/bin/openssl"
    if not os.path.isabs(openssl):
        raise ConfigError("svc.config_path", "HUB_OPENSSL")
    if env["HUB_REPO"].split("/")[0].lower() == env["HUB_FORK"].split("/")[0].lower():
        raise ConfigError("svc.config_repo", "HUB_FORK")           # the fork belongs to the bot account, never to the repository's owner
    branch = env.get("HUB_BASE_BRANCH") or "main"
    if not BRANCH.fullmatch(branch):
        raise ConfigError("svc.config_repo", "HUB_BASE_BRANCH")
    return AppConfig(_address("HUB_GITHUB_API_URL", env.get("HUB_GITHUB_API_URL") or "https://api.github.com"), int(app_id), key_file,
                     env["HUB_REPO"], env["HUB_FORK"], branch, _socket(env), int(bot), id_key, openssl)


def load_worker(env):
    """The worker's settings: the database, where the maintainers file is, how often to look. No key of any kind."""
    path = env.get("HUB_DB_PATH", "")
    if not path:
        raise ConfigError("svc.config_missing", "HUB_DB_PATH")
    url = env.get("HUB_MAINTAINERS_URL", "")
    if not url:
        raise ConfigError("svc.config_missing", "HUB_MAINTAINERS_URL")
    url = _address("HUB_MAINTAINERS_URL", url)          # the same check as every other address: https, or http for this machine only
    every = env.get("HUB_SYNC_SECONDS", "300")
    if not every.isascii() or not every.isdigit() or not 30 <= int(every) <= MAX_INTERVAL:
        raise ConfigError("svc.config_seconds", "HUB_SYNC_SECONDS")
    folder = env.get("HUB_WORKFLOWS_DIR", "")
    if folder and not os.path.isabs(folder):
        raise ConfigError("svc.config_path", "HUB_WORKFLOWS_DIR")
    purge = None
    if env.get("HUB_ID_HASH_KEY"):                       # with it (and the appender's socket) the worker deletes accounts inactive for 24 months
        if len(env["HUB_ID_HASH_KEY"]) < 32:
            raise ConfigError("svc.config_key", "HUB_ID_HASH_KEY")
        purge = PurgeConfig(env["HUB_ID_HASH_KEY"], _socket(env))
    return WorkerConfig(path, url, int(every), _load_app(env), folder or None, purge)


KINDS = ("approval", "deletion", "block", "unblock", "revoke")


class AppenderConfig:
    def __init__(self, socket_path, file, writers):
        self.socket, self.file, self.writers = socket_path, file, writers


def load_appender(env):
    """The appender's settings: where it listens and the one file it appends to. Both absolute paths."""
    values = []
    for name in ("HUB_APPENDER_SOCKET", "HUB_APPENDER_FILE"):
        value = env.get(name, "")
        if not value:
            raise ConfigError("svc.config_missing", name)
        if not os.path.isabs(value):
            raise ConfigError("svc.config_path", name)
        values.append(value)
    return AppenderConfig(*values, parse_writers(env.get("HUB_APPENDER_WRITERS", "")))


def parse_writers(text):
    """`approval=1001;deletion=1001;block=1001,1002;unblock=1001,1002`: for every kind the system user numbers (not root) that may
    write it. Every kind must be there: a kind nobody is listed for would be a kind anybody may write."""
    writers = {}
    for part in text.split(";"):
        kind, _, users = part.partition("=")
        numbers = users.split(",")
        if (kind not in KINDS + ("find",) or kind in writers or not all(n.isascii() and n.isdigit() and 0 < int(n) < 2 ** 31 for n in numbers)):
            raise ConfigError("svc.config_writers", "HUB_APPENDER_WRITERS")
        writers[kind] = frozenset(int(n) for n in numbers)
    if not set(KINDS) <= set(writers):                  # `find` (who may ask) is optional: left out, nobody may
        raise ConfigError("svc.config_writers", "HUB_APPENDER_WRITERS")
    return writers




OPERATOR = re.compile(r"[A-Za-z0-9._@-]{1,64}")
ADMIN_HOST = re.compile(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?(:[0-9]{1,5})?")


class AdminConfig:
    """The settings of the admin program (SPEC 16.14), and only those: it reads no sign-in setting and no address key."""
    host = origin = address_key = proxy_header = None

    def __init__(self, db_path, id_hash_key, appender_socket, socket_path, group, admin_host, header, operators):
        self.db_path, self.id_hash_key, self.appender_socket = db_path, id_hash_key, appender_socket
        self.admin_socket, self.admin_group, self.admin_host, self.admin_header, self.operators = socket_path, group, admin_host, header, operators

    @property
    def origins(self):
        """The `Origin` values that are the admin interface's own: https at its name, and plain http only for this machine."""
        names = ["https://" + self.admin_host]
        if self.admin_host.split(":")[0] in ("localhost", "127.0.0.1"):
            names.append("http://" + self.admin_host)
        return names


def _need(env, name):
    value = env.get(name, "")
    if not value:
        raise ConfigError("svc.config_missing", name)
    return value


def load_admin(env):
    path = _need(env, "HUB_DB_PATH")
    id_key = env.get("HUB_ID_HASH_KEY", "")
    if len(id_key) < MIN_KEY:
        raise ConfigError("svc.config_key", "HUB_ID_HASH_KEY")           # blocks need it
    paths = []
    for name in ("HUB_APPENDER_SOCKET", "HUB_ADMIN_SOCKET"):
        value = _need(env, name)
        if not os.path.isabs(value) or len(value) > 100:                  # a Unix socket path is short
            raise ConfigError("svc.config_path", name)
        paths.append(value)
    group = env.get("HUB_ADMIN_GROUP", "")
    if group and not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", group):
        raise ConfigError("svc.config_group", "HUB_ADMIN_GROUP")
    host = _need(env, "HUB_ADMIN_HOST")
    if not ADMIN_HOST.fullmatch(host):
        raise ConfigError("svc.config_url", "HUB_ADMIN_HOST")
    header = env.get("HUB_ADMIN_HEADER", "")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,63}", header):
        raise ConfigError("svc.config_header", "HUB_ADMIN_HEADER")
    operators = {}
    for item in env.get("HUB_ADMIN_OPERATORS", "").split(","):
        who, _, number = item.partition(":")
        if (not OPERATOR.fullmatch(who) or not number.isascii() or not number.isdigit() or not 0 < int(number) < 10 ** 15
                or who in operators or int(number) in operators.values()):
            raise ConfigError("svc.config_operators", "HUB_ADMIN_OPERATORS")
        operators[who] = int(number)
    return AdminConfig(path, id_key, paths[0], paths[1], group or None, host, header, operators)
