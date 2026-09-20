# Contributing

Use Python 3.11 or newer. Install the development dependencies with
`python -m pip install -e '.[dev]'`, then run `ruff check .` and `pytest` before opening a pull
request.

When frontend JavaScript changes, also run:

```bash
node --check src/artist_photo_manager/static/app.js
node --check src/artist_photo_manager/static/configuration.js
node --check src/artist_photo_manager/static/language.js
```

All user-facing text must be added to both catalogs in `artist_photo_manager/i18n.py`. Keep the
catalog key sets identical. Tests must not call Last.fm; use an injected fake fetcher.

Changes to filesystem writes must preserve the no-overwrite guarantee, reject symbolic-link
artist directories, and include a test proving that temporary or existing files are not damaged.
Uploaded content must have explicit size and format limits, private staging, and server-side
validation; browser checks are never sufficient on their own.
