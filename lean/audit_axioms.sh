#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

LAKE_BIN="${LAKE_BIN:-$(command -v lake || echo /opt/homebrew/bin/lake)}"

OUTPUT="$("$LAKE_BIN" env lean PhysRule/Audit.lean 2>&1)"
printf '%s\n' "$OUTPUT"

# Hard-fail on sorryAx, warnings, errors, or any axiom outside {propext, Classical.choice, Quot.sound}
python3 - "$OUTPUT" <<'PY'
import re, sys

text = sys.argv[1]
allowed = {"propext", "Classical.choice", "Quot.sound"}

if "sorryAx" in text or "error:" in text or "warning:" in text:
    print("AXIOM AUDIT FAILED: forbidden sorryAx/error/warning detected.", file=sys.stderr)
    sys.exit(1)

# Re-join wrapped axiom lists like:
# 'Foo' depends on axioms: [propext,
#  Classical.choice,
#  Quot.sound]
normalized = re.sub(r"\n[ \t]+", " ", text)
entries = re.findall(
    r"'([^']+)' (?:depends on axioms: \[([^\]]*)\]|does not depend on any axioms)",
    normalized,
)
if len(entries) < 20:
    print(f"AXIOM AUDIT FAILED: expected >= 20 audited theorems, found {len(entries)}", file=sys.stderr)
    sys.exit(1)

for thm, ax_str in entries:
    axs = {a.strip() for a in ax_str.split(",") if a.strip()}
    bad = axs - allowed
    if bad:
        print(f"AXIOM AUDIT FAILED: {thm} uses disallowed axioms {sorted(bad)}", file=sys.stderr)
        sys.exit(1)

print(f"AXIOM AUDIT PASSED: {len(entries)} theorems verified; 0 sorryAx; axioms <= {sorted(allowed)}.")
PY
