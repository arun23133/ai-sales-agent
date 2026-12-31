"""Typed errors raised by the AI Sales Agent platform."""


class SalesAgentError(Exception):
    """Base error; ``status`` maps cleanly onto HTTP responses."""

    status = 400


class ValidationError(SalesAgentError):
    status = 422


class NotFoundError(SalesAgentError):
    status = 404


class ConflictError(SalesAgentError):
    status = 409


class InvalidTransitionError(ConflictError):
    """Raised when a pipeline stage change is not allowed."""
