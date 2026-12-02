"""Loading and atomically saving the configuration file."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from pathlib import Path

from deep_focus import APP_ID
from deep_focus.config.models import Config

log = logging.getLogger(__name__)


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / APP_ID


class ConfigStore:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "config.json"

    def load(self) -> Config:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Config()
        except (OSError, ValueError) as exc:
            log.warning("Configuration unreadable, using defaults: %s", exc)
            self._keep_broken_copy()
            return Config()
        config, problems = Config.from_dict(raw)
        for problem in problems:
            log.warning("Configuration: %s; using the default", problem)
        return config

    def save(self, config: Config) -> None:
        """Write to a sibling temp file, flush to disk, then replace in one step."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=self.path.parent, prefix=self.path.name, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(config.to_dict(), stream, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temp)
            raise

    def _keep_broken_copy(self) -> None:
        with contextlib.suppress(OSError):
            os.replace(self.path, self.path.with_suffix(".invalid.json"))
