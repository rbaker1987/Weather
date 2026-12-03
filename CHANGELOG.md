# Changelog

## Unreleased

### Fixed

- Hourly forecast sunrise and sunset are for the place's own day. In the Pacific time zone all year, and across the US in summer, the morning's sunrise was paired with the previous evening's sunset, so every hour got a night icon and the place page showed sunrise and sunset swapped. The page also looks up today's sunrise by the place's date instead of the UTC date (#140).

### Added

- Agent map in `CLAUDE.md`: which repo or shared agent handles each kind of work, and a changelog entry inside every PR (#134).
