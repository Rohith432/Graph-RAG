"""Write docs/openapi.json from the real application. The same code always gives the same bytes.

.venv/bin/python scripts/export_openapi.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "openapi.json"
sys.path.insert(0, str(ROOT / "backend"))


def render() -> str:
    from graphrag.api import create_app
    from graphrag.app import build
    from graphrag.config import Settings

    with tempfile.TemporaryDirectory() as work:
        # Fixed settings: no .env, no provider, no downloaded model, an empty data directory.
        settings = Settings(_env_file=None, data_dir=Path(work) / "data", provider="offline", embedder="hashing")
        schema = create_app(build(settings), dist=Path(work) / "no-web-page").openapi()
    return json.dumps(schema, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}")
