"""
The `goanduisp` package provides tools for managing GoAndSwim databases.

The package is divided into three main modules:
    - `core`: provides the core functionality for interacting with the GoAndSwim databases.
    - `gasx`: reads the results directly from the GoAndSwim files (`.GasX`).
    - `io`: provides tools for reading and writing data from/to files.
"""

from .version import __version_core__, __version_io__

__all__ = [
    "__version_core__",
    "__version_io__",
]
