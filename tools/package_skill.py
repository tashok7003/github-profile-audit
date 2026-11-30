"""Package the skill as a ZIP for the Claude app (Customize -> Skills -> Upload a skill).

Usage: python tools/package_skill.py        ->  dist/github-profile-audit.zip
The ZIP's top-level folder is the skill folder, as the Claude app requires.
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins/github-profile-audit/skills/github-profile-audit"
OUT = ROOT / "dist" / "github-profile-audit.zip"

OUT.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(SKILL.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            z.write(f, Path("github-profile-audit") / f.relative_to(SKILL))
print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f} MB)")
