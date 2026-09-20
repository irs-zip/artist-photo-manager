from pathlib import Path

from artist_photo_manager.config import AppSettings
from artist_photo_manager.store import JobStore
from artist_photo_manager.worker import Worker


class FakeClient:
    image = b"validated-image"

    def inspect_artist(self, folder, _filename):
        return {
            "folder": folder.name,
            "path": str(folder),
            "status": "ready",
            "match": {"name": folder.name, "url": "https://www.last.fm/music/Test"},
            "image_url": "https://lastfm-img.freetls.fastly.net/i/u/ar0/test.jpg",
        }

    def resolve_manual(self, item, _url):
        return item

    def validated_image(self, _url):
        return self.image, 600, 600


def test_apply_twice_preserves_existing_image(tmp_path: Path):
    data = tmp_path / "data"
    artist = tmp_path / "music" / "Test Artist"
    data.mkdir()
    (data / "reports").mkdir()
    (data / "logs").mkdir()
    artist.mkdir(parents=True)
    settings = AppSettings(
        data_dir=data,
        music_root=tmp_path / "music",
        username="admin",
        password_hash="$argon2-test",
        session_secret="x" * 32,
        locale="en",
        lastfm_api_key="",
    )
    store = JobStore(settings.database_path)
    store.initialize()
    worker = Worker(settings, store)
    worker.client = FakeClient()

    scan_id = store.create("scan", {})
    worker._scan(store.next_queued())
    first_id = store.create("apply", {"scan_job_id": scan_id, "overrides": {}})
    worker._apply(store.next_queued())
    target = artist / "artist.jpg"
    assert target.read_bytes() == FakeClient.image

    target.write_bytes(b"user-owned-existing-image")
    second_id = store.create("apply", {"scan_job_id": scan_id, "overrides": {}})
    worker._apply(store.next_queued())
    assert target.read_bytes() == b"user-owned-existing-image"
    assert first_id != second_id
