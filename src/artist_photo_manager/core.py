from __future__ import annotations

import html
import json
import os
import re
import time
import unicodedata
from collections.abc import Callable
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urljoin, urlparse
from urllib.request import Request, urlopen

from .i18n import translate

LASTFM = "https://www.last.fm"
LASTFM_API = "https://ws.audioscrobbler.com/2.0/"
USER_AGENT = "artist-photo-manager/0.1 (self-hosted music library)"
MAX_DOWNLOAD = 20 * 1024 * 1024
MIN_DOWNLOAD = 1024
MIN_DIMENSION = 300
GENERIC_NAMES = {"various artists", "unknown artist"}
LASTFM_PLACEHOLDER_IDS = {"2a96cbd8b46e442fc41c2b86b821562f"}
HTML_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
JSON_ACCEPT = "application/json,text/plain;q=0.9,*/*;q=0.1"


class SearchParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_heading = False
        self.results: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = dict(attrs)
        classes = set((data.get("class") or "").split())
        if tag == "h4" and "artist-result-heading" in classes:
            self.in_heading = True
        elif tag == "a" and self.in_heading and data.get("href"):
            name = html.unescape(data.get("title") or "").strip()
            if name:
                self.results.append({"name": name, "url": urljoin(LASTFM, data["href"])})

    def handle_endtag(self, tag: str) -> None:
        if tag == "h4":
            self.in_heading = False


class MetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.image_url = ""
        self.title = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta":
            return
        data = dict(attrs)
        prop = (data.get("property") or "").lower()
        content = html.unescape(data.get("content") or "").strip()
        if prop == "og:image" and not self.image_url:
            self.image_url = content
        elif prop == "og:title" and not self.title:
            self.title = content


def normalize_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def normalize_lastfm_artist_url(value: str, locale: str = "en") -> str:
    value = value.strip()
    markdown_link = re.fullmatch(r"\[[^]]*\]\((https?://[^)]+)\)", value)
    if markdown_link:
        value = markdown_link.group(1)
    parsed = urlparse(value.strip("<>"))
    if parsed.scheme not in {"http", "https"} or (parsed.hostname or "").casefold() not in {
        "last.fm",
        "www.last.fm",
    }:
        raise ValueError(translate(locale, "error.bad_lastfm_link"))
    decoded_path = unquote(parsed.path).rstrip("/")
    parts = [part for part in decoded_path.split("/") if part]
    if len(parts) != 2 or parts[0].casefold() != "music" or not parts[1]:
        raise ValueError(translate(locale, "error.direct_artist_link"))
    return f"{LASTFM}{quote(decoded_path, safe='/+')}"


def usable_image_url(url: str) -> bool:
    parsed = urlparse(url)
    return (
        parsed.scheme == "https"
        and parsed.hostname == "lastfm-img.freetls.fastly.net"
        and "/i/u/" in parsed.path
        and parsed.path.casefold().endswith(".jpg")
        and not any(identifier in parsed.path.casefold() for identifier in LASTFM_PLACEHOLDER_IDS)
    )


def jpeg_dimensions(data: bytes, locale: str = "en") -> tuple[int, int]:
    if len(data) < 4 or data[:3] != b"\xff\xd8\xff":
        raise ValueError(translate(locale, "error.not_jpeg"))
    index = 2
    frames = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    while index + 9 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        while index < len(data) and data[index] == 0xFF:
            index += 1
        if index >= len(data):
            break
        marker = data[index]
        index += 1
        if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        if index + 2 > len(data):
            break
        length = int.from_bytes(data[index:index + 2], "big")
        if length < 2 or index + length > len(data):
            break
        if marker in frames:
            height = int.from_bytes(data[index + 3:index + 5], "big")
            width = int.from_bytes(data[index + 5:index + 7], "big")
            return width, height
        index += length
    raise ValueError(translate(locale, "error.jpeg_dimensions"))


def validate_jpeg_data(data: bytes, locale: str = "en") -> tuple[int, int]:
    if len(data) < MIN_DOWNLOAD:
        raise ValueError(translate(locale, "error.image_too_small_bytes"))
    if len(data) > MAX_DOWNLOAD:
        raise ValueError(translate(locale, "error.response_too_large"))
    width, height = jpeg_dimensions(data, locale)
    if width < MIN_DIMENSION or height < MIN_DIMENSION:
        raise ValueError(
            translate(locale, "error.image_dimensions", width=width, height=height)
        )
    return width, height


def existing_artist_image(folder: Path, filename: str = "artist.jpg") -> Path | None:
    for child in folder.iterdir():
        if child.is_file() and child.name.casefold() == filename.casefold():
            return child
    return None


def write_exclusive(target: Path, data: bytes) -> None:
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o664)
    complete = False
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        complete = True
    finally:
        if not complete:
            target.unlink(missing_ok=True)


class LastFmClient:
    def __init__(
        self,
        api_key: str = "",
        locale: str = "en",
        fetch: Callable[[str], tuple[bytes, str, str]] | None = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.locale = locale
        self.fetch = fetch or self._http_get

    def _http_get(self, url: str, attempts: int = 3) -> tuple[bytes, str, str]:
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                language = "pt-BR,pt;q=0.9,en;q=0.8" if self.locale == "pt-BR" else "en"
                hostname = (urlparse(url).hostname or "").casefold()
                accept = JSON_ACCEPT if hostname == "ws.audioscrobbler.com" else HTML_ACCEPT
                request = Request(
                    url,
                    headers={
                        "User-Agent": USER_AGENT,
                        "Accept": accept,
                        "Accept-Language": language,
                    },
                )
                with urlopen(request, timeout=25) as response:
                    body = response.read(MAX_DOWNLOAD + 1)
                    if len(body) > MAX_DOWNLOAD:
                        raise ValueError(translate(self.locale, "error.response_too_large"))
                    return body, response.headers.get_content_type(), response.geturl()
            except HTTPError as error:
                last_error = error
                if error.code not in {429, 500, 502, 503, 504}:
                    break
            except (URLError, TimeoutError) as error:
                last_error = error
            if attempt + 1 < attempts:
                time.sleep(2**attempt)
        raise RuntimeError(
            translate(self.locale, "error.lastfm_access", detail=str(last_error))
        )

    def search(self, name: str) -> list[dict[str, str]]:
        if self.api_key:
            query = urlencode(
                {
                    "method": "artist.search",
                    "artist": name,
                    "api_key": self.api_key,
                    "format": "json",
                    "limit": "5",
                }
            )
            body, _, _ = self.fetch(f"{LASTFM_API}?{query}")
            payload = json.loads(body.decode("utf-8"))
            if "error" in payload:
                raise ValueError(str(payload.get("message") or payload["error"]))
            matches = payload.get("results", {}).get("artistmatches", {}).get("artist", [])
            if isinstance(matches, dict):
                matches = [matches]
            return [
                {
                    "name": str(item.get("name", "")).strip(),
                    "url": str(item.get("url", "")).replace("http://", "https://", 1),
                }
                for item in matches[:5]
                if item.get("name") and item.get("url")
            ]
        body, _, _ = self.fetch(f"{LASTFM}/search/artists?q={quote(name)}")
        parser = SearchParser()
        parser.feed(body.decode("utf-8", "replace"))
        return parser.results[:5]

    def validate_api_key(self) -> tuple[bool, str]:
        if not self.api_key:
            return True, ""
        try:
            self.search("Cher")
            return True, ""
        except Exception as error:  # noqa: BLE001 - report provider failures to the setup UI
            return False, str(error)

    def artist_page(self, supplied_url: str) -> dict[str, str]:
        url = normalize_lastfm_artist_url(supplied_url, self.locale)
        body, _, final_url = self.fetch(url)
        if (urlparse(final_url).hostname or "").casefold() not in {"last.fm", "www.last.fm"}:
            raise ValueError(translate(self.locale, "error.redirect_domain"))
        source = body.decode("utf-8", "replace")
        folded_source = source.casefold()
        if "<title>client challenge</title>" in folded_source or (
            "javascript is disabled in your browser" in folded_source
            and "a required part of this site couldn’t load" in folded_source
        ):
            raise RuntimeError(translate(self.locale, "error.lastfm_challenge"))
        parser = MetaParser()
        parser.feed(source)
        name = re.sub(
            r"\s+music, videos, stats, and photos\s*\|\s*Last\.fm$",
            "",
            parser.title,
            flags=re.IGNORECASE,
        ).strip()
        if not name:
            raise ValueError(translate(self.locale, "error.artist_unknown"))
        if not usable_image_url(parser.image_url):
            raise ValueError(translate(self.locale, "error.no_usable_photo"))
        return {"name": name, "url": final_url, "image_url": parser.image_url}

    def validated_image(self, url: str) -> tuple[bytes, int, int]:
        if not usable_image_url(url):
            raise ValueError(translate(self.locale, "error.image_url"))
        data, content_type, _ = self.fetch(url)
        if content_type not in {"image/jpeg", "image/jpg", "application/octet-stream"}:
            raise ValueError(
                translate(self.locale, "error.image_type", detail=content_type)
            )
        width, height = validate_jpeg_data(data, self.locale)
        return data, width, height

    def inspect_artist(self, folder: Path, image_filename: str = "artist.jpg") -> dict[str, object]:
        name = folder.name
        base: dict[str, object] = {"folder": name, "path": str(folder)}
        existing = existing_artist_image(folder, image_filename)
        if existing:
            return {**base, "status": "ignored_existing", "existing_image": str(existing)}
        try:
            candidates = self.search(name)
            exact = [candidate for candidate in candidates if normalize_name(candidate["name"]) == normalize_name(name)]
            base["candidates"] = candidates
            if normalize_name(name) in GENERIC_NAMES:
                return {
                    **base,
                    "status": "review",
                    "reason": translate(self.locale, "error.generic_artist"),
                }
            if len(exact) != 1:
                reason = translate(
                    self.locale,
                    "error.no_exact_match" if not exact else "error.multiple_exact",
                )
                return {**base, "status": "review", "reason": reason}
            match = self.artist_page(exact[0]["url"])
            if normalize_name(match["name"]) != normalize_name(name):
                return {
                    **base,
                    "status": "review",
                    "reason": translate(self.locale, "error.resolved_as", name=match["name"]),
                    "match": exact[0],
                }
            _, width, height = self.validated_image(match["image_url"])
            return {
                **base,
                "status": "ready",
                "match": {"name": match["name"], "url": match["url"]},
                "image_url": match["image_url"],
                "width": width,
                "height": height,
            }
        except ValueError as error:
            return {**base, "status": "review", "reason": str(error), "candidates": base.get("candidates", [])}
        except Exception as error:  # noqa: BLE001 - one artist must not abort a full scan
            return {**base, "status": "error", "error": str(error), "candidates": base.get("candidates", [])}

    def resolve_manual(self, item: dict[str, object], supplied_url: str) -> dict[str, object]:
        match = self.artist_page(supplied_url)
        _, width, height = self.validated_image(match["image_url"])
        resolved = dict(item)
        resolved.pop("reason", None)
        resolved.pop("error", None)
        resolved.update(
            {
                "status": "ready",
                "match": {"name": match["name"], "url": match["url"], "selected_manually": True},
                "image_url": match["image_url"],
                "width": width,
                "height": height,
            }
        )
        return resolved


def write_report(path: Path, root: Path, mode: str, items: list[dict[str, object]]) -> None:
    statuses = sorted({str(item.get("status")) for item in items})
    report = {
        "schema": 1,
        "mode": mode,
        "root": str(root),
        "summary": {status: sum(item.get("status") == status for item in items) for status in statuses},
        "items": items,
    }
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    try:
        with temporary.open("x", encoding="utf-8") as output:
            json.dump(report, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_report(path: Path) -> dict[str, object]:
    with path.open(encoding="utf-8") as source:
        report = json.load(source)
    if report.get("schema") != 1 or not isinstance(report.get("items"), list):
        raise ValueError(translate("en", "error.invalid_report"))
    return report
