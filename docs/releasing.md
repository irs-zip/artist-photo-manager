# Release checklist

1. Update the version in `pyproject.toml` and `artist_photo_manager/__init__.py`.
2. Move the release notes in `CHANGELOG.md` from **Unreleased** to the release date.
3. Run the complete local validation:

   ```bash
   ruff check .
   pytest -q
   node --check src/artist_photo_manager/static/app.js
   node --check src/artist_photo_manager/static/configuration.js
   node --check src/artist_photo_manager/static/language.js
   docker build -t artist-photo-manager:release .
   ```

4. Review tracked files for credentials, private paths, databases, images, and local config.
5. Merge through `main` only after CI succeeds.
6. Create an annotated `vX.Y.Z` tag from the reviewed commit and publish release notes from the
   changelog.

The repository does not publish container images automatically. A registry workflow should be
added only after the target registry, image name, and signing policy are chosen.
