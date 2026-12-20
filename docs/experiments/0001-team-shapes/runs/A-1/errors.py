"""The one error type of roommeter: an HTTP status, a code and a message (shared by roommeter.py and pages.py)."""


class ApiError(Exception):
    def __init__(self, status, code, message=None, **extra):
        Exception.__init__(self, code)
        self.status, self.code, self.message, self.extra = status, code, message or code.replace("_", " "), extra
