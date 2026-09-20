from __future__ import annotations

import threading

from .config import AppSettings, ConfigStore
from .store import JobStore
from .worker import Worker


class Runtime:
    def __init__(self, config: ConfigStore):
        self.config = config
        self.settings: AppSettings | None = None
        self.store: JobStore | None = None
        self.worker: Worker | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self.worker is not None:
                return
            settings = self.config.load()
            settings.logs_dir.mkdir(parents=True, exist_ok=True)
            settings.reports_dir.mkdir(parents=True, exist_ok=True)
            store = JobStore(settings.database_path)
            store.initialize()
            worker = Worker(settings, store)
            worker.start()
            self.settings = settings
            self.store = store
            self.worker = worker

    def stop(self) -> None:
        with self._lock:
            if self.worker is not None:
                self.worker.stop()
            self.settings = None
            self.store = None
            self.worker = None

    def reload(self) -> None:
        self.stop()
        self.start()

    def require(self) -> tuple[AppSettings, JobStore, Worker]:
        if self.settings is None or self.store is None or self.worker is None:
            raise RuntimeError("Application runtime is not configured")
        return self.settings, self.store, self.worker
