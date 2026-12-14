"""Find, download and start a newer Windows installer from the project's GitHub releases.

The installer is run with no questions asked, so only an HTTPS asset of this repository
whose SHA-256 matches what GitHub reports for it is accepted.
"""
import ctypes
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

REPOSITORY = "Rafaleel/local-speech-to-text"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
DOWNLOADS = f"https://github.com/{REPOSITORY}/releases/download/"
HEADERS = {"User-Agent": "voice-to-text"}
NETWORK_ERRORS = (OSError, http.client.HTTPException)
ATTEMPTS = 5  # in a row without receiving anything


@dataclass
class Release:
    version: str
    url: str
    sha256: str
    size: int


def installed_version() -> Optional[str]:
    """The version of an installed Windows build; None anywhere updates do not apply."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return None
    try:
        return Path(sys._MEIPASS, "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return None


def parse_version(text) -> Optional[tuple]:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(part) for part in match.groups()) if match else None


def newer_release(current: str) -> Optional[Release]:
    """The latest release if it is newer than `current`. Any failure counts as none."""
    request = urllib.request.Request(LATEST, headers={**HEADERS, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.load(response)
    except (*NETWORK_ERRORS, ValueError):  # offline, or no release published yet (404)
        return None
    have, found = parse_version(current), parse_version(data.get("tag_name"))
    if have is None or found is None or found <= have:
        return None
    version = ".".join(str(part) for part in found)
    for asset in data.get("assets") or []:
        url, digest = asset.get("browser_download_url") or "", asset.get("digest") or ""
        if (asset.get("name") == f"voice-to-text-setup-{version}.exe" and url.startswith(DOWNLOADS)
                and re.fullmatch(r"sha256:[0-9a-f]{64}", digest) and asset.get("size")):
            return Release(version, url, digest[len("sha256:"):], asset["size"])
    return None


def _size(path: str) -> int:
    return os.path.getsize(path) if os.path.exists(path) else 0


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while data := file.read(1024 * 1024):
            digest.update(data)
    return digest.hexdigest()


def remove_installers(up_to: tuple = None, keep: str = None, folder: Optional[str] = None) -> None:
    """Delete downloaded installers: all but `keep`'s, or only those not newer than `up_to`."""
    for file in Path(folder or tempfile.gettempdir()).glob("voice-to-text-setup-*.exe*"):
        version = parse_version(file.name[len("voice-to-text-setup-"):].split(".exe")[0])
        if version is None or (up_to and version > up_to) or (keep and file.name.startswith(keep)):
            continue
        try:
            file.unlink()
        except OSError:
            pass  # still running, or already gone


def download(release: Release, progress, cancelled=lambda: False, folder: Optional[str] = None) -> Optional[str]:
    """Fetch and verify the installer, resuming after stalls. None if cancelled."""
    path = os.path.join(folder or tempfile.gettempdir(), f"voice-to-text-setup-{release.version}.exe")
    part = path + ".part"
    remove_installers(keep=os.path.basename(path), folder=folder)
    if os.path.exists(path) and _sha256(path) == release.sha256:
        progress(100)  # downloaded before, not installed yet
        return path
    failures, furthest = 0, _size(part)
    while (have := _size(part)) < release.size:
        headers = {**HEADERS, **({"Range": f"bytes={have}-"} if have else {})}
        try:
            request = urllib.request.Request(release.url, headers=headers)
            with urllib.request.urlopen(request, timeout=30) as response:
                if cancelled():  # checked before opening: a newer attempt may own the file
                    return None
                if response.status != 206:
                    have = 0  # the server sent the whole file again
                with open(part, "ab" if have else "wb") as out:
                    while data := response.read(256 * 1024):
                        if cancelled():
                            return None
                        out.write(data)
                        have += len(data)
                        progress(min(99, have * 100 // release.size))
        except NETWORK_ERRORS as error:
            print(f"[Updater] Download interrupted: {error}", flush=True)
        if cancelled():
            return None
        # Only getting further counts: a server restarting from zero each time does not.
        if _size(part) > furthest:
            failures, furthest = 0, _size(part)
        else:
            failures += 1
            if failures >= ATTEMPTS:
                raise RuntimeError("O download parou. Verifique a internet e tente de novo.")
            time.sleep(2)
    if _sha256(part) != release.sha256:
        os.remove(part)
        raise RuntimeError("O arquivo baixado não confere com o publicado e foi descartado.")
    os.replace(part, path)
    progress(100)
    return path


def launch_installer(path: str) -> None:
    """Start the installer on its own; the app must quit right after."""
    if sys.platform == "win32":
        # PyInstaller's DLL folder would be inherited and keep the old files in use.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    subprocess.Popen(
        [path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},  # for the relaunched app
    )
