from __future__ import annotations

import hmac
import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .i18n import normalize_locale


@dataclass(frozen=True)
class BootstrapSettings:
    data_dir: Path
    base_path: str
    allowed_hosts: tuple[str, ...]
    secure_cookies: bool

    @classmethod
    def from_env(cls) -> BootstrapSettings:
        data_dir = Path(os.getenv("APM_DATA_DIR", "./data")).expanduser().resolve()
        data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        base_path = os.getenv("APM_BASE_PATH", "").strip().rstrip("/")
        if base_path and not base_path.startswith("/"):
            raise RuntimeError("APM_BASE_PATH must start with /")
        hosts = tuple(
            item.strip()
            for item in os.getenv("APM_ALLOWED_HOSTS", "*").split(",")
            if item.strip()
        )
        return cls(
            data_dir=data_dir,
            base_path=base_path,
            allowed_hosts=hosts or ("*",),
            secure_cookies=os.getenv("APM_SECURE_COOKIES", "false").lower()
            in {"1", "true", "yes", "on"},
        )


@dataclass(frozen=True)
class AppSettings:
    data_dir: Path
    music_root: Path
    username: str
    password_hash: str
    session_secret: str
    locale: str
    lastfm_api_key: str
    image_filename: str = "artist.jpg"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "jobs.db"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"


class ConfigStore:
    def __init__(self, bootstrap: BootstrapSettings):
        self.bootstrap = bootstrap
        self.config_path = bootstrap.data_dir / "config.json"
        self.bootstrap_path = bootstrap.data_dir / "bootstrap.json"
        self._bootstrap = self._load_or_create_bootstrap()

    def _atomic_json(self, path: Path, value: dict[str, Any]) -> None:
        temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                json.dump(value, output, ensure_ascii=False, indent=2)
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def _load_or_create_bootstrap(self) -> dict[str, str]:
        if self.bootstrap_path.exists():
            with self.bootstrap_path.open(encoding="utf-8") as source:
                value = json.load(source)
            if len(value.get("session_secret", "")) < 32:
                raise RuntimeError("Invalid bootstrap session secret")
            return value
        value = {
            "session_secret": secrets.token_urlsafe(48),
            "setup_token": secrets.token_urlsafe(24),
        }
        self._atomic_json(self.bootstrap_path, value)
        print("\nArtist Photo Manager setup token:", value["setup_token"], "\n", flush=True)
        return value

    @property
    def session_secret(self) -> str:
        return self._bootstrap["session_secret"]

    @property
    def installed(self) -> bool:
        return self.config_path.is_file()

    def check_setup_token(self, supplied: str) -> bool:
        expected = self._bootstrap.get("setup_token", "")
        return bool(expected) and hmac.compare_digest(expected, supplied.strip())

    def load_raw(self) -> dict[str, Any]:
        if not self.installed:
            raise RuntimeError("Application setup is not complete")
        with self.config_path.open(encoding="utf-8") as source:
            return json.load(source)

    def load(self) -> AppSettings:
        value = self.load_raw()
        return AppSettings(
            data_dir=self.bootstrap.data_dir,
            music_root=Path(value["music_root"]).expanduser().resolve(),
            username=str(value["username"]),
            password_hash=str(value["password_hash"]),
            session_secret=self.session_secret,
            locale=normalize_locale(str(value.get("locale", "en"))),
            lastfm_api_key=str(value.get("lastfm_api_key", "")),
            image_filename=str(value.get("image_filename", "artist.jpg")),
        )

    def save_initial(
        self,
        *,
        username: str,
        password_hash: str,
        music_root: Path,
        locale: str,
        lastfm_api_key: str,
    ) -> None:
        if self.installed:
            raise RuntimeError("Application is already configured")
        self._atomic_json(
            self.config_path,
            {
                "schema": 1,
                "username": username.strip(),
                "password_hash": password_hash,
                "music_root": str(music_root.resolve()),
                "locale": normalize_locale(locale),
                "lastfm_api_key": lastfm_api_key.strip(),
                "image_filename": "artist.jpg",
            },
        )
        self._bootstrap["setup_token"] = ""
        self._atomic_json(self.bootstrap_path, self._bootstrap)

    def update(
        self,
        *,
        music_root: Path,
        locale: str,
        lastfm_api_key: str | None,
    ) -> None:
        value = self.load_raw()
        value["music_root"] = str(music_root.resolve())
        value["locale"] = normalize_locale(locale)
        if lastfm_api_key is not None:
            value["lastfm_api_key"] = lastfm_api_key.strip()
        self._atomic_json(self.config_path, value)
