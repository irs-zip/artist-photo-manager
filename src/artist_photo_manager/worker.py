from __future__ import annotations

import os
import threading
import time
import uuid
from pathlib import Path

from .config import AppSettings
from .core import LastFmClient, existing_artist_image, read_report, write_exclusive, write_report
from .store import JobStore, utc_now
from .uploads import delete_staged_upload, load_staged_upload


class Worker:
    def __init__(self, settings: AppSettings, store: JobStore):
        self.settings = settings
        self.store = store
        self.client = LastFmClient(settings.lastfm_api_key, settings.locale)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="artist-photos-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=10)

    def notify(self) -> None:
        self._wake.set()

    def report_path(self, job_id: str, mode: str) -> Path:
        uuid.UUID(job_id)
        return self.settings.reports_dir / f"{job_id}-{mode}.json"

    def music_root(self) -> Path:
        root = self.settings.music_root.resolve()
        if not root.is_dir() or not os.access(root, os.R_OK | os.X_OK):
            raise PermissionError(f"Music library unavailable: {root}")
        return root

    def _loop(self) -> None:
        while not self._stop.is_set():
            job = self.store.next_queued()
            if job is None:
                self._wake.wait(timeout=2)
                self._wake.clear()
                continue
            try:
                output = self._scan(job) if job["kind"] == "scan" else self._apply(job)
                message = (
                    "Analysis completed" if self.settings.locale == "en" else "Análise concluída"
                ) if job["kind"] == "scan" else (
                    "Images processed" if self.settings.locale == "en" else "Imagens processadas"
                )
                self.store.update(
                    job["id"], status="completed", finished_at=utc_now(), progress=100,
                    message=message, output_path=str(output), error=None,
                )
            except Exception as error:  # noqa: BLE001 - worker boundary records failed jobs
                self.store.update(
                    job["id"], status="failed", finished_at=utc_now(), progress=100,
                    message=(
                        "Processing failed"
                        if self.settings.locale == "en"
                        else "Falha no processamento"
                    ),
                    error=str(error),
                )

    def _scan(self, job: dict) -> Path:
        root = self.music_root()
        folders = sorted(
            (path for path in root.iterdir() if path.is_dir() and not path.is_symlink()),
            key=lambda path: path.name.casefold(),
        )
        items: list[dict[str, object]] = []
        for index, folder in enumerate(folders, start=1):
            item = self.client.inspect_artist(folder, self.settings.image_filename)
            items.append(item)
            progress = 10 + round(index / max(len(folders), 1) * 80)
            self.store.update(
                job["id"], progress=progress,
                message=(
                    f"Analyzing {index}/{len(folders)} — {folder.name}"
                    if self.settings.locale == "en"
                    else f"Analisando {index}/{len(folders)} — {folder.name}"
                ),
            )
            if item["status"] != "ignored_existing" and index < len(folders):
                time.sleep(0.25)
        output = self.report_path(job["id"], "scan")
        write_report(output, root, "scan", items)
        return output

    def _apply(self, job: dict) -> Path:
        root = self.music_root()
        scan_job_id = str(job["payload"].get("scan_job_id", ""))
        report = read_report(self.report_path(scan_job_id, "scan"))
        if Path(str(report.get("root", ""))).resolve() != root:
            raise ValueError("The report does not match the configured library")
        overrides = job["payload"].get("overrides") or {}
        if not isinstance(overrides, dict):
            raise TypeError("Invalid manual selections")
        uploads = job["payload"].get("uploads") or {}
        if not isinstance(uploads, dict):
            raise TypeError("Invalid uploaded photo selections")
        source_items = report["items"]
        if not isinstance(source_items, list):
            raise TypeError("Invalid report")
        results: list[dict[str, object]] = []
        for index, raw_item in enumerate(source_items, start=1):
            item = dict(raw_item)
            folder_name = str(item.get("folder", ""))
            source_folder = root / folder_name
            folder = source_folder.resolve()
            if source_folder.is_symlink() or folder.parent != root or not folder.is_dir():
                result = {**item, "status": "error", "error": "Invalid artist folder"}
            elif existing := existing_artist_image(folder, self.settings.image_filename):
                result = {**item, "status": "ignored_existing", "existing_image": str(existing)}
            else:
                uploaded_data: bytes | None = None
                upload_token = str(uploads.get(folder_name, ""))
                if upload_token:
                    try:
                        uploaded_data, metadata = load_staged_upload(
                            self.settings.data_dir,
                            upload_token,
                            locale=self.settings.locale,
                            scan_job_id=scan_job_id,
                            folder=folder_name,
                        )
                        item = {
                            **item,
                            "status": "ready",
                            "match": {
                                "name": folder_name,
                                "selected_manually": True,
                                "uploaded_manually": True,
                            },
                            "width": metadata["width"],
                            "height": metadata["height"],
                        }
                        item.pop("reason", None)
                        item.pop("error", None)
                        item.pop("image_url", None)
                    except (OSError, ValueError) as error:
                        item = {**item, "status": "review", "reason": str(error)}
                elif supplied_url := overrides.get(folder_name):
                    try:
                        item = self.client.resolve_manual(item, str(supplied_url))
                    except ValueError as error:
                        item = {**item, "status": "review", "reason": str(error)}
                if item.get("status") != "ready":
                    result = item
                else:
                    try:
                        if uploaded_data is not None:
                            data = uploaded_data
                            width = int(item["width"])
                            height = int(item["height"])
                        else:
                            data, width, height = self.client.validated_image(
                                str(item["image_url"])
                            )
                        target = folder / self.settings.image_filename
                        write_exclusive(target, data)
                        result = {
                            **item, "status": "downloaded", "target": str(target),
                            "width": width, "height": height, "bytes": len(data),
                        }
                        if uploaded_data is not None:
                            result["local_photo"] = True
                    except FileExistsError:
                        result = {
                            **item,
                            "status": "ignored_existing",
                            "reason": f"{self.settings.image_filename} already exists",
                        }
                    except ValueError as error:
                        result = {**item, "status": "review", "reason": str(error)}
                if upload_token and result.get("status") in {
                    "downloaded",
                    "ignored_existing",
                }:
                    delete_staged_upload(self.settings.data_dir, upload_token)
            results.append(result)
            self.store.update(
                job["id"], progress=10 + round(index / max(len(source_items), 1) * 80),
                message=(
                    f"Processing {index}/{len(source_items)} — {folder_name}"
                    if self.settings.locale == "en"
                    else f"Processando {index}/{len(source_items)} — {folder_name}"
                ),
            )
        output = self.report_path(job["id"], "apply")
        write_report(output, root, "apply", results)
        return output
