"""Errors that the CLI shows to the user as a clear message (exit code 1), never as a traceback."""


class DevLensError(Exception):
    """Base class for expected failures: bad input, a failed clone, a limit exceeded."""


class AnalysisCancelledError(DevLensError):
    """The caller asked the analysis to stop."""
