#!/usr/bin/env bash
# Optional scheduled model refresh. No credentials, prompts or session logs are shared.
set -euo pipefail
exec uv run --no-project --with tomlkit python "$HOME/.agents/scripts/bootstrap.py" --models-only "$@"
