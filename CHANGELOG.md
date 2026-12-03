# Changelog

## Unreleased

### Fixed

- Model verification on the models page counts a day as finished by the place's own date. On a US evening the server's UTC date is already the next day, so the unfinished day was scored from part of its observations (#141).

### Added

- Agent map in `CLAUDE.md`: which repo or shared agent handles each kind of work, and a changelog entry inside every PR (#134).
