"""Start the Imagination MCP server from a checkout or the Codex plugin cache."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "skills/banana/scripts")]

if __name__ == "__main__":
    from imagination.bridge import main

    raise SystemExit(main())
