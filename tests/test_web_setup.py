import re
from pathlib import Path

from fastapi.testclient import TestClient

from artist_photo_manager.config import BootstrapSettings
from artist_photo_manager.main import create_app


def csrf_from(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match
    return match.group(1)


def test_first_run_configures_library_and_opens_settings(tmp_path: Path):
    data = tmp_path / "config"
    data.mkdir()
    music = tmp_path / "music"
    album = music / "EXID" / "Street"
    album.mkdir(parents=True)
    (album / "track.opus").write_bytes(b"audio")
    bootstrap = BootstrapSettings(
        data_dir=data,
        base_path="",
        allowed_hosts=("testserver",),
        secure_cookies=False,
    )
    app = create_app(bootstrap)
    token = app.state.config._bootstrap["setup_token"]

    with TestClient(app) as client:
        first = client.get("/", follow_redirects=False)
        assert first.status_code == 303
        assert first.headers["location"] == "/setup"

        page = client.get("/setup")
        assert "Português (Brasil)" in page.text
        csrf = csrf_from(page.text)

        diagnostic = client.post(
            "/api/setup/directory-test",
            headers={"X-CSRF-Token": csrf},
            json={"path": str(music), "setup_token": token},
        )
        assert diagnostic.status_code == 200
        assert diagnostic.json()["readable"] is True
        assert diagnostic.json()["writable"] is True

        browser = client.post(
            "/api/setup/directory-browse",
            headers={"X-CSRF-Token": csrf},
            json={"path": str(tmp_path), "setup_token": token},
        )
        assert browser.status_code == 200
        assert "music" in {item["name"] for item in browser.json()["directories"]}

        complete = client.post(
            "/setup",
            data={
                "csrf": csrf,
                "setup_token": token,
                "username": "admin",
                "password": "a-strong-password",
                "password_confirm": "a-strong-password",
                "music_root": str(music),
                "api_key": "",
                "locale": "pt-BR",
            },
            follow_redirects=False,
        )
        assert complete.status_code == 303
        assert complete.headers["location"] == "/"
        assert app.state.config.installed

        home = client.get("/")
        assert home.status_code == 200
        assert "Fotos de artistas" in home.text
        _, _, worker = app.state.runtime.require()
        worker.client.artist_page = lambda url: {
            "name": "EXID",
            "url": url,
            "image_url": "https://lastfm-img.freetls.fastly.net/i/u/ar0/example.jpg",
        }
        previews = client.post(
            "/api/candidates/preview",
            headers={"X-CSRF-Token": csrf_from(home.text)},
            json={"urls": ["https://www.last.fm/music/EXID"]},
        )
        assert previews.status_code == 200
        assert previews.json()["items"][0]["name"] == "EXID"
        settings = client.get("/settings")
        assert settings.status_code == 200
        assert str(music) in settings.text

    restarted = create_app(bootstrap)
    with TestClient(restarted) as client:
        login_page = client.get("/login")
        csrf = csrf_from(login_page.text)
        login = client.post(
            "/login",
            data={
                "csrf": csrf,
                "username": "admin",
                "password": "a-strong-password",
            },
            follow_redirects=False,
        )
        assert login.status_code == 303
        assert login.headers["location"] == "/"
        status = client.get("/api/status")
        assert status.status_code == 200
        assert status.json()["root"] == str(music.resolve())


def test_language_can_be_changed_before_login(tmp_path: Path):
    data = tmp_path / "config"
    data.mkdir()
    app = create_app(
        BootstrapSettings(
            data_dir=data,
            base_path="",
            allowed_hosts=("testserver",),
            secure_cookies=False,
        )
    )
    with TestClient(app) as client:
        page = client.get("/setup", headers={"Accept-Language": "en"})
        assert "Set up Artist Photos" in page.text
        response = client.post(
            "/locale",
            data={
                "csrf": csrf_from(page.text),
                "locale": "pt-BR",
                "next_path": "/setup",
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert "Configurar Fotos de artistas" in response.text


def test_setup_api_rejects_wrong_token(tmp_path: Path):
    data = tmp_path / "config"
    data.mkdir()
    app = create_app(
        BootstrapSettings(data_dir=data, base_path="", allowed_hosts=("testserver",), secure_cookies=False)
    )
    with TestClient(app) as client:
        csrf = csrf_from(client.get("/setup").text)
        response = client.post(
            "/api/setup/directory-test",
            headers={"X-CSRF-Token": csrf},
            json={"path": str(tmp_path), "setup_token": "wrong"},
        )
        assert response.status_code == 403

        browse = client.post(
            "/api/setup/directory-browse",
            headers={"X-CSRF-Token": csrf},
            json={"path": "/", "setup_token": "wrong"},
        )
        assert browse.status_code == 403
