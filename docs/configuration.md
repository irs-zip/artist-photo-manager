# Configuration and first run

Only bootstrap settings are supplied outside the web interface:

| Variable | Default | Purpose |
|---|---:|---|
| `APM_DATA_DIR` | `./data` | Persistent configuration, SQLite database and reports |
| `APM_HOST` | `0.0.0.0` | Listen address |
| `APM_PORT` | `8000` | Listen port |
| `APM_ALLOWED_HOSTS` | `*` | Optional comma-separated Host header allow-list |
| `APM_BASE_PATH` | empty | Advanced reverse-proxy path prefix |
| `APM_SECURE_COOKIES` | `false` | Set `true` only when the browser always uses HTTPS |

On the first start the application creates `bootstrap.json` with mode `0600` and prints a
one-time setup token. Open `/setup` and configure:

1. Interface language.
2. Administrator username and password.
3. Library path as visible inside the process or container.
4. Optional Last.fm API key.

The path can be entered directly or selected with the protected directory browser. The browser
shows only real directories visible to the application process, ignores symbolic links, and does
not read or display file contents.

The directory test verifies existence, traversal, listing, opening a library file, filesystem
mount mode, and temporary-file creation/removal in both the root and a sample artist folder.
It never modifies music files.

After setup, the token is invalidated. Library and Last.fm settings remain available under
**Settings**. Password hashes use Argon2. Configuration and secrets are stored in
`APM_DATA_DIR/config.json` with mode `0600`; protect and back up that directory.

## Review and manual photos

An exact Last.fm match is queued automatically. Uncertain results stay in **Review**, where every
candidate is shown with its own photo. The administrator can approve a candidate, supply another
Last.fm artist link, or upload a local JPEG.

Manual photos must be JPEG, no larger than 20 MiB, and at least 300 × 300 pixels. Accepted uploads
are stored under `APM_DATA_DIR/uploads` with private permissions and a random identifier. They are
bound to the current scan and artist folder, removed after a successful write, and expired after
24 hours when cleanup next runs. They never bypass exclusive creation of `artist.jpg`.
