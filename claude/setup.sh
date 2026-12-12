#!/usr/bin/env bash
# Refresh links after a skill or plugin update. Full installation belongs to bootstrap.
set -euo pipefail
exec uv run --no-project --with tomlkit python "$HOME/.agents/scripts/bootstrap.py" --claude-links "$@"
