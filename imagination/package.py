"""Package only the runtime, manifests, instructions, and license from HEAD."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    ".agents/plugins/marketplace.json",
    ".codex-plugin/plugin.json",
    ".github/README.md",
    "LICENSE",
    "imagination/MAINTENANCE.md",
    "imagination/__init__.py",
    "imagination/server.py",
    "imagination/bridge.py",
    "imagination/catalog.py",
    "imagination/credentials.py",
    "imagination/mcp.json",
    "imagination/skills/imagination/SKILL.md",
    "skills/banana/references/models.json",
    "skills/banana/references/prompt-engineering.md",
    "skills/banana/references/review-and-recovery.md",
    "skills/banana/scripts/approval_store.py",
    "skills/banana/scripts/banana_core.py",
    "skills/banana/scripts/cost_tracker.py",
    "skills/banana/scripts/mcp_server.py",
    "skills/banana/scripts/portfolio.py",
    "skills/banana/scripts/typeset.py",
)


def build(destination: Path) -> None:
    # Pin one commit even when the working tree changes during packaging.
    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", *args], cwd=ROOT)

    revision = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    files = {name: git("show", f"{revision}:{name}") for name in FILES}
    files["README.md"] = files.pop(".github/README.md").replace(b"](../", b"](")
    files["REVISION"] = (revision + "\n").encode("ascii")
    with ZipFile(destination, "x") as package:
        for name, data in files.items():
            entry = ZipInfo("Imagination/" + name)
            entry.external_attr = 0o100644 << 16
            package.writestr(entry, data, compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Specify one new ZIP path.")
    build(Path(sys.argv[1]))
