import json
from pathlib import Path

from artist_photo_manager.config import BootstrapSettings, ConfigStore


def bootstrap(tmp_path: Path) -> BootstrapSettings:
    return BootstrapSettings(
        data_dir=tmp_path / "config",
        base_path="",
        allowed_hosts=("testserver",),
        secure_cookies=False,
    )


def test_initial_config_is_created_with_private_permissions(tmp_path):
    settings = bootstrap(tmp_path)
    settings.data_dir.mkdir()
    store = ConfigStore(settings)
    token = store._bootstrap["setup_token"]

    music = tmp_path / "music"
    music.mkdir()
    store.save_initial(
        username="admin",
        password_hash="$argon2id$test",
        music_root=music,
        locale="pt_BR",
        lastfm_api_key="secret-key",
    )

    loaded = store.load()
    assert loaded.locale == "pt-BR"
    assert loaded.music_root == music.resolve()
    assert loaded.lastfm_api_key == "secret-key"
    assert not store.check_setup_token(token)
    assert store.config_path.stat().st_mode & 0o777 == 0o600
    assert json.loads(store.config_path.read_text())["schema"] == 1


def test_update_keeps_saved_api_key_when_none(tmp_path):
    settings = bootstrap(tmp_path)
    settings.data_dir.mkdir()
    store = ConfigStore(settings)
    music = tmp_path / "music"
    other = tmp_path / "other"
    music.mkdir()
    other.mkdir()
    store.save_initial(
        username="admin",
        password_hash="$argon2id$test",
        music_root=music,
        locale="en",
        lastfm_api_key="keep-me",
    )
    store.update(music_root=other, locale="pt-BR", lastfm_api_key=None)
    assert store.load().lastfm_api_key == "keep-me"
    assert store.load().music_root == other.resolve()

