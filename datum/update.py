"""Looks for a newer version of Datum on GitHub. Only runs when asked to.

Nothing about the person or their designs is sent: it's the same request a web
browser makes when it opens the releases page.
"""

import hashlib
import json
import re
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPO = "JacksonEwald/Datum"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
BIGGEST = 1_000_000_000


class UpdateError(Exception):
    """Something went wrong that the person can read."""


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    notes: str
    url: str
    sha256: str


def version_key(text) -> tuple:
    """0.2.0 is newer than 0.1.9, and 0.2.0b1 comes before 0.2.0."""
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?", text)
    if not match:
        raise UpdateError("GitHub's answer had a version number Datum doesn't understand.")
    major, minor, small, stage, number = match.groups()
    return int(major), int(minor), int(small), stage or "z", int(number or 0)


def _get(url, accept):
    request = urllib.request.Request(url, headers={"User-Agent": "Datum", "Accept": accept})
    try:
        return urllib.request.urlopen(request, timeout=20)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise UpdateError("No released version was found.") from None
        raise UpdateError(f"GitHub answered with an error ({error.code}). Try later.") from None
    except OSError:
        raise UpdateError("Couldn't reach GitHub. Check your internet connection.") from None


def find_newer(current) -> Release | None:
    """The newest release if it's newer than this one, or None."""
    with _get(LATEST, "application/vnd.github+json") as answer:
        try:
            data = json.loads(answer.read(5_000_000))
            version = data["tag_name"].removeprefix("v")
            if version_key(version) <= version_key(current):
                return None
            asset = next(a for a in data["assets"] if a["name"].endswith("-setup.exe"))
            url, digest = asset["browser_download_url"], asset["digest"]
            notes = str(data.get("body") or "")
        except StopIteration:
            raise UpdateError("There's a newer version, but its installer isn't ready.") from None
        except (ValueError, KeyError, TypeError, AttributeError):
            raise UpdateError("Datum didn't understand GitHub's answer.") from None
    if not url.startswith(DOWNLOADS) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest or ""):
        raise UpdateError("The update doesn't look right, so Datum won't download it.")
    return Release(version, notes, url, digest.removeprefix("sha256:"))


def download(release, progress=lambda done, total: None, cancelled=lambda: False) -> Path:
    """Download the installer and check it arrived exactly as published."""
    target = Path(tempfile.mkdtemp(prefix="datum-update-")) / f"Datum-{release.version}-setup.exe"
    check, done = hashlib.sha256(), 0
    try:
        with _get(release.url, "application/octet-stream") as answer, open(target, "wb") as file:
            total = int(answer.headers.get("Content-Length") or 0)
            while block := answer.read(256 * 1024):
                if cancelled():
                    raise Cancelled
                done += len(block)
                if done > BIGGEST:
                    raise UpdateError("The download is far too big, so Datum stopped it.")
                check.update(block)
                file.write(block)
                progress(done, total)
        if check.hexdigest() != release.sha256:
            raise UpdateError("The download was damaged. Please try again.")
    except BaseException as error:
        target.unlink(missing_ok=True)
        target.parent.rmdir()
        if isinstance(error, OSError):
            raise UpdateError("The download stopped. Please try again.") from None
        raise
    return target
