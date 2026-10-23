"""Importing this package registers every source adapter."""
from . import chapters, district, glossary  # noqa: F401
from .base import adapter_for_key, all_adapters, get_adapter  # noqa: F401
