# Changelog

## Unreleased

### Added

- Agent map in `CLAUDE.md`: which repo or shared agent handles each kind of work, and a changelog entry inside every PR (#134).

### Changed

- `make test` runs the same pytest command as CI, and the `clear_cache.py` script, which never cleared a running server's cache, is removed (#137).
