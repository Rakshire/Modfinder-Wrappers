"""Shared exception types."""


class ModFinderLinuxError(Exception):
    """Base class for expected user-facing failures."""


class DiscoveryError(ModFinderLinuxError):
    """Raised when Steam, a game, or a Proton runtime cannot be found."""


class InstallError(ModFinderLinuxError):
    """Raised when installation or bootstrapping fails."""


class LaunchError(ModFinderLinuxError):
    """Raised when ModFinder cannot be launched safely."""
