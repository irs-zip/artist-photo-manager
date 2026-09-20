from pathlib import Path

from artist_photo_manager.diagnostics import diagnose_directory


def test_directory_diagnostic_reads_writes_and_cleans_up(tmp_path: Path):
    music = tmp_path / "music"
    album = music / "Artist" / "Album"
    album.mkdir(parents=True)
    (album / "track.opus").write_bytes(b"audio")

    result = diagnose_directory(str(music))

    assert result["readable"] is True
    assert result["writable"] is True
    assert all(check["ok"] for check in result["checks"])
    assert not list(music.glob(".artist-photo-manager-write-test-*"))
    assert not list((music / "Artist").glob(".artist-photo-manager-write-test-*"))


def test_missing_directory_fails_without_creating_it(tmp_path: Path):
    missing = tmp_path / "missing"
    result = diagnose_directory(str(missing))
    assert result["readable"] is False
    assert result["writable"] is False
    assert not missing.exists()

