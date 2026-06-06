# Changelog

All major EchoGroup releases are preserved with annotated Git tags.

## v1.0.0-alpha.1 - 2026-06-06

First release of the rewritten Bun/TypeScript architecture.

### Added

- Ink TUI with single-persona and autonomous multi-agent group conversations.
- Capability-based plugin system with enable, disable, hot reload and failure isolation.
- Plugin management and settings panels.
- Sticker, Feedback, Simulation, Fun, Long-Term Intelligence and Telegram plugins.
- Decision Database, Digital Twin Predictor, Personality Drift, AI CTO and Digital Museum.
- SQLite storage, Persona Analyzer, OpenAI-compatible LLM provider and Docker deployment.
- CI checks for TypeScript, tests and Biome.

### Changed

- Replaced the Python prototype with a Bun/TypeScript workspace.
- Group conversations now use relevance ranking and LLM speaker arbitration.
- Persona legacy traits are normalized without discarding their source values.
- Intelligence schemas are rebuilt by explicit schema version during alpha development.

### Removed

- Legacy Python runtime, packaging, service scripts and tests.

## Versioning

- Major product milestones receive an annotated tag such as `v1.0.0`, `v1.1.0` or `v2.0.0`.
- Pre-release milestones use SemVer suffixes such as `-alpha.1`, `-beta.1` and `-rc.1`.
- Existing tags are immutable. Fixes are released under a new version rather than moving or overwriting a tag.
