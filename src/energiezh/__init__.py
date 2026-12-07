"""energiezh — cerveau de gestion énergétique de la maison."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("energiezh")
except PackageNotFoundError:  # pragma: no cover - paquet non installé
    __version__ = "0.0.0+inconnu"
