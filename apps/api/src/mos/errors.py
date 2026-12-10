class InvariantError(RuntimeError):
    """A row that must exist (seeded by migrations or tied to a live session) is missing."""


def must[T](value: T | None, what: str) -> T:
    if value is None:
        raise InvariantError(f"{what} is missing")
    return value
