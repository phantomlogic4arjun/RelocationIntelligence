# Cross-platform development policy

macOS, Windows and Linux are supported development environments from the first implementation.

- Use `pathlib` for filesystem paths and avoid hardcoded home directories.
- Use Python APIs instead of shelling out where practical.
- Keep shell-specific commands inside clearly named platform scripts.
- Use UTF-8 and normalized line endings via `.gitattributes`.
- Do not assume POSIX permissions, symlinks or case-sensitive filesystems.
- Avoid case-only filename differences.
- Do not assume `.venv/bin/python`; resolve the interpreter from the active environment or use platform-aware scripts.
- Keep configuration in environment variables and validate it at startup.
- Test path handling, process invocation, cancellation and database URLs on Windows.
- CI must run supported checks on macOS, Windows and Linux.
- Database integration tests may use a dedicated Linux PostgreSQL service initially, but migration and application compatibility must also be verified on collaborator platforms before release.
