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
                 github_url="https://github.com", github_api_url="https://api.github.com", id_hash_key=None, appender_socket=None):
        self.db_path, self.host, self.port, self.address_key, self.proxy_header = db_path, host, port, address_key, proxy_header
        self.id_hash_key, self.appender_socket = id_hash_key, appender_socket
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
    return Config(path, host, int(port), key, header or None, tuple(v or None for v in oauth), urls["HUB_GITHUB_URL"], urls["HUB_GITHUB_API_URL"],
                  id_key or None, sock or None)


MAX_INTERVAL = 600              # a copy is believed 15 minutes (roles.MAX_AGE): one missed sync must not use it all up


class WorkerConfig:
    def __init__(self, db_path, maintainers_url, interval):
        self.db_path, self.maintainers_url, self.interval = db_path, maintainers_url, interval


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
    return WorkerConfig(path, url, int(every))


class AppenderConfig:
    def __init__(self, socket_path, file):
        self.socket, self.file = socket_path, file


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
    return AppenderConfig(*values)


OPERATOR = re.compile(r"[A-Za-z0-9._@-]{1,64}")


class AdminConfig(Config):
    """The settings of the admin program (SPEC 16.14): the ordinary ones plus its own port, the name of the header the tailnet
    proxy puts the caller's identity in, and the list of operators (identity to a number for the audit log)."""
    def __init__(self, base, port, header, operators):
        self.__dict__.update(base.__dict__)
        self.port, self.admin_header, self.operators = port, header, operators


def load_admin(env):
    base = load(env)
    if not base.id_hash_key:
        raise ConfigError("svc.config_key", "HUB_ID_HASH_KEY")           # blocks need it
    port = env.get("HUB_ADMIN_PORT", "8766")
    if not port.isascii() or not port.isdigit() or not 1024 <= int(port) <= 65535 or int(port) == base.port:
        raise ConfigError("svc.config_port", "HUB_ADMIN_PORT")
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
    return AdminConfig(base, int(port), header, operators)
