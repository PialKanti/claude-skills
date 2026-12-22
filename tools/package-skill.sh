#!/usr/bin/env bash
# Package one skill folder as an uploadable .skill file (a ZIP with the folder at the top).
#   ./tools/package-skill.sh pdf-to-azw3        -> dist/pdf-to-azw3.skill
#   ./tools/package-skill.sh --all              -> one .skill per skill folder
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist

package() {
  local skill="${1%/}"
  [[ -f "$skill/SKILL.md" ]] || { echo "No SKILL.md in '$skill'" >&2; exit 1; }
  local name
  name=$(sed -n 's/^name:[[:space:]]*//p' "$skill/SKILL.md" | head -1)
  [[ "$name" == "$skill" ]] || { echo "Folder '$skill' does not match name '$name' in SKILL.md" >&2; exit 1; }
  rm -f "dist/$skill.skill"
  if command -v zip >/dev/null 2>&1; then
    zip -rq "dist/$skill.skill" "$skill" \
        -x "$skill/examples/*" "$skill/docs/*" "$skill/tests/*" "*/__pycache__/*" "*.pyc" "*/_work/*" "*/out/*"
  else
    # No 'zip' (e.g. Git Bash on Windows): use Python's zipfile with the same exclusions.
    local py="" p
    for p in python3 python; do
      if "$p" -c 'import zipfile' >/dev/null 2>&1; then py="$p"; break; fi
    done
    [[ -n "$py" ]] || { echo "Need 'zip' or Python to package skills" >&2; exit 1; }
    "$py" - "$skill" "dist/$skill.skill" <<'PY'
import os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
skip_dirs = {"__pycache__", "_work", "out"}
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs
                         and not (rel == "." and d in ("examples", "docs", "tests")))
        for f in sorted(files):
            if f.endswith(".pyc"):
                continue
            path = os.path.join(root, f)
            z.write(path, path.replace(os.sep, "/"))
PY
  fi
  echo "dist/$skill.skill"
}

if [[ "${1:-}" == "--all" ]]; then
  for d in */; do
    if [[ -f "$d/SKILL.md" ]]; then package "$d"; fi
  done
else
  package "${1:?usage: package-skill.sh <skill-folder> | --all}"
fi
