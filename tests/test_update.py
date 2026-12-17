import hashlib
import io
import json
import urllib.error

import pytest

from datum import update

PROGRAM = b"pretend installer" * 50000


class Answer(io.BytesIO):
    headers = {"Content-Length": str(len(PROGRAM))}


def github(monkeypatch, tag="v0.2.0", program=PROGRAM, **changes):
    asset = {
        "name": "Datum-0.2.0-setup.exe",
        "browser_download_url": update.DOWNLOADS + "v0.2.0/Datum-0.2.0-setup.exe",
        "digest": "sha256:" + hashlib.sha256(PROGRAM).hexdigest(),
        **changes,
    }
    release = {"tag_name": tag, "body": "New things", "assets": [{"name": "other.zip"}, asset]}
    asked = []

    def urlopen(request, timeout):
        asked.append(request)
        return Answer(json.dumps(release).encode() if request.full_url == update.LATEST else program)

    monkeypatch.setattr(update.urllib.request, "urlopen", urlopen)
    return asked


def test_versions_are_in_the_right_order():
    order = ["0.1.0a3", "0.1.0b1", "0.1.0", "0.1.9", "0.1.10", "0.2.0rc1", "0.2.0", "1.0.0"]
    assert sorted(reversed(order), key=update.version_key) == order


def test_finds_and_downloads_a_newer_version(monkeypatch):
    asked = github(monkeypatch)
    release = update.find_newer("0.1.0")
    assert (release.version, release.notes) == ("0.2.0", "New things")
    seen = []
    path = update.download(release, lambda done, total: seen.append((done, total)))
    assert path.read_bytes() == PROGRAM and path.name == "Datum-0.2.0-setup.exe"
    assert seen[-1] == (len(PROGRAM), len(PROGRAM))
    assert all(r.get_header("User-agent") == "Datum" for r in asked)


@pytest.mark.parametrize("current", ["0.2.0", "0.3.0"])
def test_nothing_newer(monkeypatch, current):
    github(monkeypatch)
    assert update.find_newer(current) is None


@pytest.mark.parametrize("changes", [
    {"browser_download_url": "https://example.com/Datum-0.2.0-setup.exe"},
    {"digest": None},
    {"digest": "sha256:short"},
    {"name": "something.zip"},
    {"tag": "banana"},
])
def test_strange_answers_are_refused(monkeypatch, changes):
    github(monkeypatch, **changes)
    with pytest.raises(update.UpdateError):
        update.find_newer("0.1.0")


def test_a_damaged_download_is_thrown_away(monkeypatch, tmp_path):
    monkeypatch.setattr(update.tempfile, "mkdtemp", lambda prefix: str(tmp_path / "x"))
    (tmp_path / "x").mkdir()
    github(monkeypatch, program=PROGRAM + b"!")
    with pytest.raises(update.UpdateError, match="damaged"):
        update.download(update.find_newer("0.1.0"))
    assert not (tmp_path / "x").exists()


def test_cancel_stops_and_cleans_up(monkeypatch, tmp_path):
    monkeypatch.setattr(update.tempfile, "mkdtemp", lambda prefix: str(tmp_path / "x"))
    (tmp_path / "x").mkdir()
    github(monkeypatch)
    with pytest.raises(update.Cancelled):
        update.download(update.find_newer("0.1.0"), cancelled=lambda: True)
    assert not (tmp_path / "x").exists()


@pytest.mark.parametrize("error, words", [
    (urllib.error.URLError("offline"), "internet"),
    (urllib.error.HTTPError("", 404, "", {}, None), "No released"),
    (urllib.error.HTTPError("", 403, "", {}, None), "403"),
])
def test_network_trouble_is_explained(monkeypatch, error, words):
    def urlopen(request, timeout):
        raise error
    monkeypatch.setattr(update.urllib.request, "urlopen", urlopen)
    with pytest.raises(update.UpdateError, match=words):
        update.find_newer("0.1.0")
