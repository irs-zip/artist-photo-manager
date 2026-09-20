# Artist Photo Manager

Artist Photo Manager is a self-hosted web application that finds artist images on Last.fm,
lets an administrator review uncertain matches, and creates only missing `artist.jpg` files.
It is designed for Navidrome-style music libraries, but it does not depend on Navidrome.

The application is configured entirely from the browser after the server starts. It supports
English and Brazilian Portuguese.

## Safety guarantees

- Existing `artist.jpg` files are never overwritten.
- Artist folders are scanned one level below the configured library root.
- Symbolic-link artist folders are ignored.
- Downloads are size, type and dimension checked.
- Writes use exclusive file creation.
- The setup screen runs real read/write tests and removes its temporary files.

## Quick start with Docker Compose

1. Copy `.env.example` to `.env`.
2. Set `MUSIC_PATH`, `APM_UID` and `APM_GID` for your host (`id -u` and `id -g`).
3. Create `config` and make it writable by that UID/GID.
4. Run `docker compose up -d`.
5. Read the one-time setup token with `docker compose logs artist-photo-manager`.
6. Open `http://localhost:8000/setup` and complete the web setup.

The host directory in `MUSIC_PATH` is mounted at `/music` by the example Compose file. Enter
`/music` in the setup screen. The application validates the effective permissions of its own
process; it does not change host ownership or ACLs.

Example preparation on Linux:

```bash
cp .env.example .env
mkdir -p config
sudo chown "$(id -u):$(id -g)" config
docker compose up -d
```

## Last.fm

A Last.fm API key is optional. The setup and settings screens link to the official
[API account page](https://www.last.fm/api/account/create) and can validate the supplied key.
When configured, the key is used by the documented `artist.search` API. Without a key, the
application uses its legacy public search mode. Artist photos are validated from the public
artist-page metadata before download.

API keys, passwords, databases and local configuration are stored under `/config` and must not
be committed. Users are responsible for complying with the Last.fm terms and applicable image
rights.

## Native Debian or LXC

See [Debian and LXC installation](docs/debian-lxc.md). The core application has no Proxmox,
ZFS, TLS, DNS or reverse-proxy dependency.

## Development

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
.venv/bin/ruff check .
```

Run locally:

```bash
APM_DATA_DIR=./data .venv/bin/artist-photo-manager
```

## Documentation

- [Configuration and first run](docs/configuration.md)
- [Debian and LXC installation](docs/debian-lxc.md)
- [Security policy](SECURITY.md)
- [Português do Brasil](README.pt-BR.md)

## License

MIT License. Third-party services and images have their own terms and licenses.
