"""
The `goanduisp` package provides tools for managing GoAndSwim databases.

The package is divided into four main modules:
    - `core`: provides the core functionality for interacting with the GoAndSwim databases.
    - `gasx`: reads the results directly from the GoAndSwim files (`.GasX`) and orders
      their races.
    - `io`: provides tools for reading and writing data from/to files.
    - `portal`: converts the entries exported by the UISP portal for GoAndSwim.
"""

from .version import __version_core__, __version_io__

__all__ = [
    "__version_core__",
    "__version_io__",
]
