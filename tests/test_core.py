import json
from pathlib import Path

import pytest

from artist_photo_manager.core import (
    HTML_ACCEPT,
    JSON_ACCEPT,
    LastFmClient,
    existing_artist_image,
    normalize_name,
)


class FakeHeaders:
    def get_content_type(self):
        return "text/html"


class FakeResponse:
    headers = FakeHeaders()

    def __init__(self, url):
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, _limit):
        return b"ok"

    def geturl(self):
        return self.url


def test_lastfm_api_key_uses_documented_artist_search():
    requested = []

    def fetch(url):
        requested.append(url)
        body = {
            "results": {
                "artistmatches": {
                    "artist": [{"name": "EXID", "url": "http://www.last.fm/music/EXID"}]
                }
            }
        }
        return json.dumps(body).encode(), "application/json", url

    matches = LastFmClient(api_key="key", fetch=fetch).search("EXID")
    assert "method=artist.search" in requested[0]
    assert "api_key=key" in requested[0]
    assert matches == [{"name": "EXID", "url": "https://www.last.fm/music/EXID"}]


def test_without_key_uses_legacy_public_search():
    def fetch(url):
        assert "/search/artists?q=EXID" in url
        return (
            b'<h4 class="artist-result-heading"><a href="/music/EXID" title="EXID">EXID</a></h4>',
            "text/html",
            url,
        )

    assert LastFmClient(fetch=fetch).search("EXID")[0]["name"] == "EXID"


def test_http_client_declares_the_expected_response_type(monkeypatch):
    requests = []

    def fake_urlopen(request, timeout):
        assert timeout == 25
        requests.append(request)
        return FakeResponse(request.full_url)

    monkeypatch.setattr("artist_photo_manager.core.urlopen", fake_urlopen)
    client = LastFmClient()
    client._http_get("https://www.last.fm/music/EXID", attempts=1)
    client._http_get("https://ws.audioscrobbler.com/2.0/?method=artist.search", attempts=1)

    assert requests[0].get_header("Accept") == HTML_ACCEPT
    assert requests[1].get_header("Accept") == JSON_ACCEPT


def test_artist_page_reports_lastfm_client_challenge():
    challenge = b"<html><head><title>Client Challenge</title></head></html>"
    client = LastFmClient(fetch=lambda url: (challenge, "text/html", url))

    with pytest.raises(RuntimeError, match="browser verification"):
        client.artist_page("https://www.last.fm/music/EXID")


def test_existing_image_is_case_insensitive(tmp_path: Path):
    target = tmp_path / "Artist.JPG"
    target.write_bytes(b"existing")
    assert existing_artist_image(tmp_path) == target
    assert normalize_name("  Ａｉｍｅｒ ") == normalize_name("Aimer")
