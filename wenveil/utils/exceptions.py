class WenVeilError(Exception):
    """Base error that is safe to present to the local UI."""


class InvalidDocxError(WenVeilError):
    """The input is not a supported, valid DOCX package."""


class XmlPartError(WenVeilError):
    """An OOXML part could not be parsed or modified safely."""


class ReplacementConflictError(WenVeilError):
    """Requested text replacements overlap or cannot be located."""


class PackageValidationError(WenVeilError):
    """A generated DOCX package failed structural validation."""


class ModelResponseError(WenVeilError):
    """The model returned a response that cannot be trusted."""


class TaskCancelledError(WenVeilError):
    """The user cancelled an in-progress recognition task."""
