class ValidationError(ValueError):
    """An input cannot support the declared analysis."""


class PanelMICError(Exception):
    """Base class for refused laboratory-table and panel-data input."""


class TableValidationError(PanelMICError):
    """Laboratory table or panel data that cannot be analysed, with the reason in the message."""
