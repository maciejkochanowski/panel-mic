"""Validate table structure before any row can become a dictionary."""

from collections import Counter

from .errors import TableValidationError as ValidationError


def check_header(names: list[str]) -> None:
    """Blank headings may contain only blank data; nonblank headings must be unique."""
    seen = Counter(name.strip().casefold() for name in names if name.strip())
    repeated = sorted(name for name, count in seen.items() if count > 1)
    if repeated:
        raise ValidationError("the header repeats column " + ", ".join(repeated)
                              + "; keep one column per name")


def checked_row(names: list[str], values: list[str], number: int) -> dict[str, str] | None:
    """Reject structural ambiguity and return all named fields of a nonempty row."""
    if not any(value.strip() for value in values):
        return None
    if len(values) != len(names):
        raise ValidationError(f"table row {number} has {len(values)} fields; "
                              f"the header has {len(names)}")
    if any(value.strip() for name, value in zip(names, values) if not name.strip()):
        raise ValidationError(f"table row {number} contains data in an unnamed column")
    return {name: value for name, value in zip(names, values) if name.strip()}
