# Changelog

## 0.3.0 - Unreleased

- Allow a reviewed artist to use a manually uploaded JPEG instead of a Last.fm match.
- Validate uploaded photos before queueing them and preserve the non-overwrite guarantee.

## 0.2.0 - Unreleased

- Add a protected, read-only server directory browser to setup and settings.
- Show candidate artist photos when a review card is opened.

## 0.1.2 - Unreleased

- Request explicit HTML responses from Last.fm artist pages instead of receiving its JavaScript-only client challenge.
- Report browser verification responses separately from unknown artists.

## 0.1.1 - Unreleased

- Review candidates can be approved directly without copying or typing their Last.fm URL.
- The manual Last.fm link is now an alternative shown only when no candidate is correct.

## 0.1.0 - Unreleased

- Standalone FastAPI application extracted from Automation Hub.
- Browser-based first-run setup protected by a one-time token.
- English and Brazilian Portuguese interfaces.
- Browser configuration and validation for the music directory and Last.fm API key.
- Docker Compose and Debian/LXC deployment documentation.
- Non-destructive `artist.jpg` analysis, review and download workflow.
