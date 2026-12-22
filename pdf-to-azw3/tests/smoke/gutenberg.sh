#!/usr/bin/env bash
# Smoke test on public-domain books from Project Gutenberg (not committed).
# Each book is rendered to PDF by calibre (with page numbers and an outline), and
# a second copy has the outline stripped by pdftocairo, so both modes are tested.
# The three books are converted side by side.
#   tools/run-in-docker.sh bash pdf-to-azw3/tests/smoke/gutenberg.sh [OUT]
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-$HERE/../out/smoke}"
mkdir -p "$OUT/dl"
declare -A BOOKS=([1342]="pride-and-prejudice" [46]="a-christmas-carol" [84]="frankenstein")
convert_book() {
  local id=$1 name epub v
  name=${BOOKS[$id]}
  epub="$OUT/dl/$name.epub"
  [ -s "$epub" ] || curl -sfL -A "pdf-to-azw3-smoke-test" -o "$epub" "https://www.gutenberg.org/ebooks/$id.epub.noimages"
  [ -s "$OUT/$name-outline.pdf" ] || ebook-convert "$epub" "$OUT/$name-outline.pdf" --pdf-page-numbers \
      --paper-size a5 --pdf-default-font-size 13 --pdf-page-margin-top 50 --pdf-page-margin-bottom 50 >/dev/null 2>&1
  [ -s "$OUT/$name-plain.pdf" ] || pdftocairo -pdf "$OUT/$name-outline.pdf" "$OUT/$name-plain.pdf"
  for v in outline plain; do
    rm -rf "$OUT/$name-$v"
    python3 "$HERE/../../scripts/pdf2azw3.py" "$OUT/$name-$v.pdf" --out-dir "$OUT/$name-$v" > "$OUT/$name-$v.log" 2>&1
    [ -f "$OUT/$name-$v/report.json" ] || { echo "$name-$v: CONVERSION FAILED"; tail -5 "$OUT/$name-$v.log"; continue; }
    python3 - "$OUT/$name-$v/report.json" "$name-$v" <<'PY'
import json, sys
r = json.load(open(sys.argv[1])); s = r['structure']
bad = [c['check'] + ': ' + c['detail'][:140] for c in r['validation']['checks'] if c['status'] in ('fail', 'warn')]
print(f"{sys.argv[2]:28} src={s['toc_source']:8} parts={s['parts']} chapters={s['chapters']} sections={s['sections']} "
      f"unmatched={len(s['unmatched_toc'])} start={str(s.get('start_reading'))[:30]!r} back={s['back_matter_share']:.0%} "
      f"overall={r['validation']['overall']} lone={len(r.get('lone_heading_screens') or [])}")
for b in bad: print('     ', b)
PY
  done
}
for id in "${!BOOKS[@]}"; do convert_book "$id" & done
wait
