"""Small standard-library download helpers."""

from __future__ import annotations

import hashlib
import shutil
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .errors import InstallError

USER_AGENT = f"owlcat-modfinder-linux/{__version__}"


@dataclass(frozen=True)
class DownloadResult:
    path: Path
    final_url: str
    size: int


def sha512_file(path: str | Path) -> str:
    digest = hashlib.sha512()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_file(url: str, destination: str | Path, timeout: int = 90) -> DownloadResult:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f"{destination.name}.part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final_url = response.geturl()
            with open(temporary, "wb") as output:
                shutil.copyfileobj(response, output, length=1024 * 512)
        temporary.replace(destination)
    except (OSError, urllib.error.URLError) as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise InstallError(f"failed to download {url}: {exc}") from exc
    return DownloadResult(path=destination, final_url=final_url, size=destination.stat().st_size)
