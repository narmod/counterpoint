"""SearXNG: a free, open-source metasearch engine run next to Counterpoint (service `searxng` of the
docker-compose file). It asks many engines at once (Bing, DuckDuckGo, Qwant, Mojeek, Brave, Yahoo, Wikinews…)
and keeps no log, so investigations do not depend on Google alone.

SearXNG only answers in JSON when its settings allow it: Counterpoint writes that settings file in its own
data folder (`searxng/settings.yml`), which the searxng service reads.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

DEFAULT_URL = os.environ.get("COUNTERPOINT_SEARX_URL", "http://searxng:8080")

SETTINGS = """# Written by Counterpoint. SearXNG reads it (SEARXNG_SETTINGS_PATH). Delete it to get it written again.
use_default_settings: true
general:
  instance_name: "Counterpoint search"
server:
  secret_key: "{key}"
  limiter: false
  image_proxy: false
  public_instance: false
search:
  safe_search: 0
  formats:
    - html
    - json
"""


def ensure_settings(data_dir: Path) -> Path | None:
    """Write the SearXNG settings file once. Returns its path, or None if the folder is not writable."""
    folder = Path(data_dir) / "searxng"
    path = folder / "settings.yml"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if not path.exists() or "- json" not in path.read_text(encoding="utf-8", errors="ignore"):
            path.write_text(SETTINGS.format(key=secrets.token_hex(32)), encoding="utf-8")
        return path
    except OSError:
        return None


def time_range(days: int) -> str | None:
    if days <= 1:
        return "day"
    if days <= 7:
        return "week"
    if days <= 31:
        return "month"
    if days <= 366:
        return "year"
    return None
