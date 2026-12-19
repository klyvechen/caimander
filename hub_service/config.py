"""Settings from environment variables (SPEC 16.1). No secret is in the repository; a message names the variable, never the value."""
import ipaddress
import re

NAMES = ("HUB_DB_PATH", "HUB_HOST", "HUB_PORT", "HUB_ADDRESS_KEY", "HUB_PROXY_HEADER")
MIN_KEY = 32


class ConfigError(Exception):
    """key is an i18n key, name the variable it is about."""
    def __init__(self, key, name):
        super().__init__(name)
        self.key, self.name = key, name


class Config:
    def __init__(self, db_path, host, port, address_key, proxy_header=None):
        self.db_path, self.host, self.port, self.address_key, self.proxy_header = db_path, host, port, address_key, proxy_header


def _loopback(host):
    if host == "localhost":
        return "127.0.0.1"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None
    return host if address.version == 4 and address.is_loopback else None      # the local server speaks IPv4 only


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
    return Config(path, host, int(port), key, header or None)
