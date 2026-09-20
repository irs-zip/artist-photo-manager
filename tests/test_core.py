import json
from pathlib import Path

from artist_photo_manager.core import LastFmClient, existing_artist_image, normalize_name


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


def test_existing_image_is_case_insensitive(tmp_path: Path):
    target = tmp_path / "Artist.JPG"
    target.write_bytes(b"existing")
    assert existing_artist_image(tmp_path) == target
    assert normalize_name("  Ａｉｍｅｒ ") == normalize_name("Aimer")

