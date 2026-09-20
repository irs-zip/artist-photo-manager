from __future__ import annotations

import os
import secrets
from pathlib import Path


def _check(name: str, ok: bool, detail: str = "") -> dict[str, object]:
    return {"name": name, "ok": ok, "detail": detail}


def _temporary_write(directory: Path) -> tuple[bool, str]:
    target = directory / f".artist-photo-manager-write-test-{secrets.token_hex(8)}"
    descriptor: int | None = None
    try:
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(descriptor, b"permission-test\n")
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = None
        target.unlink()
        return True, ""
    except OSError as error:
        return False, f"{error.strerror or error.__class__.__name__} ({error.errno})"
    finally:
        if descriptor is not None:
            os.close(descriptor)
        target.unlink(missing_ok=True)


def diagnose_directory(value: str) -> dict[str, object]:
    supplied = Path(value).expanduser()
    root = supplied.resolve(strict=False)
    checks: list[dict[str, object]] = []

    exists = root.exists() and root.is_dir()
    checks.append(_check("directory.exists", exists, str(root)))
    if not exists:
        return {"path": str(root), "readable": False, "writable": False, "checks": checks}

    traversable = os.access(root, os.R_OK | os.X_OK)
    checks.append(_check("directory.traverse", traversable))
    if not traversable:
        return {"path": str(root), "readable": False, "writable": False, "checks": checks}

    try:
        entries = list(root.iterdir())
        listable = True
        list_detail = f"{len(entries)} entries"
    except OSError as error:
        entries = []
        listable = False
        list_detail = f"{error.strerror or error.__class__.__name__} ({error.errno})"
    checks.append(_check("directory.list", listable, list_detail))

    artist_dirs = [entry for entry in entries if entry.is_dir() and not entry.is_symlink()]
    sample_file: Path | None = None
    for artist in artist_dirs[:25]:
        try:
            for child in artist.iterdir():
                if child.is_file() and not child.is_symlink():
                    sample_file = child
                    break
                if child.is_dir() and not child.is_symlink():
                    try:
                        sample_file = next(
                            candidate
                            for candidate in child.iterdir()
                            if candidate.is_file() and not candidate.is_symlink()
                        )
                    except (StopIteration, OSError):
                        pass
                if sample_file:
                    break
        except OSError:
            continue
        if sample_file:
            break

    if sample_file:
        try:
            with sample_file.open("rb") as source:
                source.read(1)
            checks.append(_check("directory.read", True, str(sample_file.relative_to(root))))
            file_readable = True
        except OSError as error:
            checks.append(
                _check("directory.read", False, f"{error.strerror or error.__class__.__name__} ({error.errno})")
            )
            file_readable = False
    else:
        checks.append(_check("directory.read_empty", listable))
        file_readable = listable

    try:
        read_only = bool(os.statvfs(root).f_flag & os.ST_RDONLY)
        checks.append(_check("directory.mount_rw", not read_only))
    except OSError as error:
        read_only = True
        checks.append(_check("directory.mount_rw", False, str(error)))

    root_write, root_detail = _temporary_write(root)
    checks.append(_check("directory.write_root", root_write, root_detail))

    artist_write = root_write
    sampled_artist_dirs = artist_dirs[:5]
    if sampled_artist_dirs:
        artist_results = [
            (artist, *_temporary_write(artist)) for artist in sampled_artist_dirs
        ]
        artist_write = all(result[1] for result in artist_results)
        failed = [
            f"{artist.name}: {detail}" for artist, ok, detail in artist_results if not ok
        ]
        detail = "; ".join(failed) if failed else f"{len(sampled_artist_dirs)} folders"
        checks.append(_check("directory.write_artist", artist_write, detail))

    readable = traversable and listable and file_readable
    writable = readable and not read_only and root_write and artist_write
    return {
        "path": str(root),
        "readable": readable,
        "writable": writable,
        "artist_folders_sampled": len(sampled_artist_dirs),
        "checks": checks,
    }
