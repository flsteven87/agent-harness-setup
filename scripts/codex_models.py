"""Resolve stable subscription models from the receiving Codex CLI."""
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib


def catalog(*, home: Path | None = None, cwd=None) -> list:
    env = {**os.environ, "CODEX_HOME": str(home)} if home else None
    try:
        result = subprocess.run(["codex", "debug", "models"], cwd=cwd, env=env,
                                capture_output=True, text=True, check=True, timeout=30)
        models = json.loads(result.stdout)["models"]
        if not isinstance(models, list):
            raise ValueError("models is not a list")
        return models
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(f"Cannot read Codex model catalog: {exc}") from exc


def latest(models: list, family: str, *, account: Path | None = None) -> str:
    """Use shipped TOML and the last installed version as lower bounds."""
    pattern = re.compile(rf"gpt-([0-9]+(?:\.[0-9]+)*)-{family}")

    def version(slug):
        match = isinstance(slug, str) and pattern.fullmatch(slug)
        return tuple(map(int, match[1].split("."))) if match else ()

    slugs = (row.get("slug") for row in models if isinstance(row, dict) and row.get("visibility") == "list")
    newest = max(slugs, key=version, default=None)
    selected = version(newest)
    if not selected:
        raise RuntimeError(f"No listed stable Codex {family} model.")
    source = Path(__file__).resolve().parents[1] / "codex"
    home = Path.home() / ".codex"
    paths = ([source / "config.base.toml", home / "config.toml", home / "agents/explorer.toml"]
             if family == "astra" else [source / "agents/researcher.toml", home / "agents/researcher.toml"])
    if family == "astra":
        paths.append((account or Path(os.environ.get("CODEX_HOME", home))) / "config.toml")
    for path in paths:
        if path.is_file():
            floor = tomllib.loads(path.read_text()).get("model")
            if version(floor) > selected:
                raise RuntimeError(f"Codex must list {floor} or newer. Refresh the {family} catalog.")
    return newest


if __name__ == "__main__":
    print(latest(catalog(), "astra"))
