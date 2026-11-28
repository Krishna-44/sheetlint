"""Checks. Importing this package registers the default set."""

from .base import Check, Context, all_checks, register  # noqa: F401
from . import consistency, references, structure  # noqa: F401,E402

__all__ = ["Check", "Context", "all_checks", "register"]
