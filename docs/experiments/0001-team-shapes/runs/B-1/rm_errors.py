class ApiError(Exception):
    """An answer {"error": code, "message": message} with the given HTTP status."""

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def not_found():
    return ApiError(404, "not_found", "Not found.")


def forbidden():
    return ApiError(403, "forbidden", "Your role may not do this.")


def bad_field(message):
    return ApiError(400, "bad_field", message)
