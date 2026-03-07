from __future__ import annotations

import sys
from pathlib import Path


def _prepare_import_path() -> None:
    root = Path(__file__).resolve().parent
    candidates = [
        root,
        root / "backend-fastapi",
        Path("/home/site/wwwroot"),
        Path("/home/site/wwwroot/backend-fastapi"),
        Path("/tmp/zipdeploy/extracted"),
        Path("/tmp/zipdeploy/extracted/backend-fastapi"),
    ]
    for path in candidates:
        if not path.exists():
            continue
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


_prepare_import_path()

from mvp_api.app import app  # noqa: E402

__all__ = ["app"]
