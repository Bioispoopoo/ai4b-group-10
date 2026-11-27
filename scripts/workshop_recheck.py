#!/usr/bin/env python3
"""Validate completed workshop recheck evidence, then run the kit's recheck command.

The evidence file is drafted by the kit from the checker's own words, printed back and
confirmed before this runs:

    python scripts/defect_ledger.py draft-recheck DEF-001 --person --checker "Bea Example" \
        --recorder <model id> --said "<what the checker said, verbatim>" \
        --criterion "<the objection, restated>" --method "<what the checker compared>" \
        --outcome pass --evidence-ref workspace/sandbox/B/recheck-DEF-001.md \
        --limitations "<what the recheck did not cover>" --adequacy adequate --contrary none \
        --object workspace/sandbox/A/results.md --out workspace/sandbox/B/recheck-DEF-001.json

    python scripts/workshop_recheck.py DEF-001 --evidence workspace/sandbox/B/recheck-DEF-001.json

What the workshop asks beyond the kit: the recheck rests on a file of the checker's own
evidence in the repository, the corrected file is the one hashed, and nothing is left as a
FILL placeholder. A checker who also made the fix is a self-check: the kit records it as such
and this script says so, because the partner's recheck is the one the workshop asks for.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOT_STATED = "not stated"


def strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, str):
        yield value


def validate(evidence: dict, defect_id: str, root: pathlib.Path = ROOT) -> list[str]:
    problems = []
    placeholders = [text for text in strings(evidence) if text.strip().startswith("FILL")]
    if placeholders:
        problems.append(f"{len(placeholders)} FILL value(s) remain")
    target = evidence.get("target", {})
    if target.get("defect_id") != defect_id:
        problems.append("target.defect_id does not match the command")
    corrected = root / str(target.get("corrected_object", ""))
    if target.get("corrected_object", NOT_STATED) == NOT_STATED or not corrected.is_file():
        problems.append("target.corrected_object is not a file in this repository")
    elif target.get("object_hash") != hashlib.sha256(corrected.read_bytes()).hexdigest():
        problems.append("target.object_hash does not match the corrected file")
    reference = evidence.get("recheck", {}).get("evidence_ref", "")
    if not reference or reference == NOT_STATED or not (root / reference).is_file():
        problems.append("recheck.evidence_ref must name the independent evidence file")
    if evidence.get("recheck", {}).get("outcome", "").strip().lower() not in ("pass", "fail"):
        problems.append("recheck.outcome must be pass or fail, as the checker said it")
    try:
        timestamp = dt.datetime.fromisoformat(evidence.get("recheck", {}).get("timestamp", ""))
        if timestamp.utcoffset() is None:
            raise ValueError
    except (TypeError, ValueError):
        problems.append("recheck.timestamp must be an ISO timestamp with an offset")
    limits = evidence.get("limits", {})
    if limits.get("adequacy") not in ("adequate", "inadequate", "unknown"):
        problems.append("limits.adequacy must be adequate, inadequate or unknown")
    # Two fields the kit's draft leaves out; a hand-written file may state them, as booleans.
    if "essential_context_missing" in limits and not isinstance(limits["essential_context_missing"], bool):
        problems.append("limits.essential_context_missing must be true or false")
    implemented = evidence.get("accountability", {}).get("checker_implemented")
    if implemented is not None and not isinstance(implemented, bool):
        problems.append("accountability.checker_implemented must be true or false")
    return problems


def self_check_note(evidence: dict) -> str:
    """Say so when the checker is the one who made the fix; the kit records it as a self-check."""
    checker = str(evidence.get("accountability", {}).get("checker", "")).strip().lower()
    implementer = str(evidence.get("response", {}).get("implementer", "")).strip().lower()
    if evidence.get("accountability", {}).get("checker_implemented") is True or (checker and checker == implementer):
        return ("the checker also made the fix: the kit records this as a self-check, and it does not stand in "
                "for the recheck by the partner who raised the row")
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("defect_id")
    parser.add_argument("--evidence", required=True, type=pathlib.Path)
    args = parser.parse_args()
    evidence_path = args.evidence.resolve()
    try:
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        sys.exit(f"cannot read recheck evidence: {exc}")
    problems = validate(evidence, args.defect_id)
    if problems:
        for problem in problems:
            print(f"ERROR: {problem}", file=sys.stderr)
        print("nothing was recorded: the ledger is unchanged", file=sys.stderr)
        return 2
    note = self_check_note(evidence)
    if note:
        print(f"NOTE: {note}")
    result = subprocess.run([sys.executable, "scripts/defect_ledger.py", "verify", args.defect_id,
                             "--evidence", str(evidence_path)], cwd=ROOT)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
