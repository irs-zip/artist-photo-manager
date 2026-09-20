# Security policy

Do not open public issues containing passwords, API keys, setup tokens, directory listings or
private library paths. Report suspected vulnerabilities privately to the repository maintainer.

Supported releases receive security fixes on the latest minor version. Rotate the Last.fm key and
administrator password if `/config` is exposed. A new installation must not be exposed to an
untrusted network until its one-time setup token has been claimed.

The application intentionally accepts only JPEG manual uploads, limits them to 20 MiB, validates
their dimensions server-side, and stores them outside the music library until the final confirmed
write. Keep `APM_DATA_DIR` private because it contains configuration, job reports, and temporarily
staged photos.
