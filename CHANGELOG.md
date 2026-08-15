# Changelog

## 1.1.0 — 2026-08-14

### Added

- On-demand systemd automounting for reliable access after reboot.
- A confirmed, backed-up migration for legacy SMBMount fstab entries.
- Validation and regression coverage for fstab, credentials, rollback, and ownership boundaries.

### Security

- Connection tests now use temporary mode-`600` credential files instead of exposing passwords in process arguments.
- Host, share, mount-point, username, password, and domain values reject unsafe control characters.
- Removal and migration operations are restricted to SMBMount-managed credential paths.

### Fixed

- Failed mounts now roll back their fstab entry, credential file, and newly created mount point.
- Fstab fields are escaped correctly, malformed numeric fields no longer crash parsing, and updates are atomic.
- Fstab backup names are collision-resistant.
- Credential filenames are deterministic and collision-resistant.
- The documented `dev` dependency extra is now defined.
