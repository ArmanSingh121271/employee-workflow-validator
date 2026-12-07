"""Domain exceptions mapped to structured HTTP error responses."""


class DomainError(Exception):
    """Base application error carrying an HTTP status code and safe message."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class NotFoundError(DomainError):
    def __init__(self, message: str) -> None:
        super().__init__(404, message)


class ConflictError(DomainError):
    def __init__(self, message: str) -> None:
        super().__init__(409, message)


class ForbiddenError(DomainError):
    def __init__(self, message: str) -> None:
        super().__init__(403, message)


class ValidationRuleError(DomainError):
    def __init__(self, message: str) -> None:
        super().__init__(422, message)


class ServiceUnavailableError(DomainError):
    def __init__(self, message: str) -> None:
        super().__init__(503, message)
