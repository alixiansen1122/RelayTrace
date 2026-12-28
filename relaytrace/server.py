"""Web entry point."""

from pathlib import Path

from .gateway import serve

__all__ = ["ROOT", "serve"]

ROOT = Path(__file__).resolve().parent.parent
