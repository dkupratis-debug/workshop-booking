"""Reject changed or untracked generated assets after the TypeScript build."""

import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
result = subprocess.run(
    ["git", "status", "--porcelain", "--untracked-files=all", "--", "src/workshop_booking/static"],
    cwd=root,
    check=True,
    capture_output=True,
    text=True,
)
if result.stdout.strip():
    raise SystemExit("Commit the complete generated assets after building:\n" + result.stdout)
print("Generated assets match the tracked files.")
