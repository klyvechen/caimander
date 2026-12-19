"""The log (SPEC 16.5). A line holds only: time, the route template, the status, the request id and the internal user id.
Never the body, the path as sent, the query, a header, an address, a token or a name. Anything not written through
`request()` is replaced by a fixed text (an exception keeps only its class name), so a careless `logger.info(text)` cannot leak."""
import hashlib
import hmac
import logging

NAME = "hub_service"
logger = logging.getLogger(NAME)
logger.addHandler(logging.NullHandler())      # until `setup`, nothing is printed by the stock last-resort handler


class _Only(logging.Filter):
    def filter(self, record):
        if hasattr(record, "hub_fields") or hasattr(record, "hub_scrubbed"):       # a second handler sees the first one's work
            return True
        record.hub_scrubbed = True
        kind = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else None
        record.msg, record.args, record.exc_info, record.exc_text, record.stack_info = (
            "unlogged text (%s)" % kind if kind else "unlogged text", (), None, None, None)
        return True


class _Format(logging.Formatter):
    def format(self, record):
        fields = getattr(record, "hub_fields", None)
        when = self.formatTime(record, "%Y-%m-%dT%H:%M:%SZ")
        if fields is None:
            return "%s - - - %s" % (when, record.getMessage())
        line = "%s %s %s %s user=%s" % ((when,) + tuple(fields[:4]))
        return line if len(fields) < 5 else "%s operator=%s" % (line, fields[4])


def setup(stream, level=logging.INFO):
    """Send the service's log to `stream` through the filter. Returns the handler (to remove it)."""
    handler = logging.StreamHandler(stream)
    handler.addFilter(_Only())
    formatter = _Format()
    formatter.converter = __import__("time").gmtime
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return handler


def request(route, status, request_id, user_id=None, operator=None):
    fields = (route, status, request_id, "-" if user_id is None else int(user_id))
    logger.info("request", extra={"hub_fields": fields if operator is None else fields + (int(operator),)})


def address_hash(key, address, day):
    """A keyed hash of a client address with a key that changes every day: for rate limits only, never logged. It is
    pseudonymisation, not anonymisation (ADR 0002 section 9)."""
    daily = hmac.new(key.encode(), ("day:" + day).encode(), hashlib.sha256).digest()
    return hmac.new(daily, address.encode(), hashlib.sha256).hexdigest()
