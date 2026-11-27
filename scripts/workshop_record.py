#!/usr/bin/env python3
"""Prepare and finalize one workshop trace record in two short steps.

The kit's own routine (`trace_record.py keep`) keeps the whole session transcript. In the
workshop the person tells their agent the task in their own words, the agent passes those
words to this script verbatim, and it writes the same record shape the kit verifies, holding
only the words the person said for the record. The first command writes an ignored draft. The
person reads the words, the summary and the checks, then the second command binds that
disclosure review and promotes the record into ai/records/. Only then does the script print
the Record line.

    python scripts/workshop_record.py --id 20261103-A-task --by "Ada Example" \
        --prompt "<the person's own words to the agent, exactly as they said them>" \
        --summary "<what the agent read first, what it chose and why, and which files it wrote>" \
        --check "code-test|python workspace/sandbox/A/<script>.py|<what was compared with what>|<the result>|workspace/sandbox/A/results.md"

    -> draft: workspace/record-staging/20261103-A-task

    # Read evidence.json, summary.md and checks.jsonl, then:
    python scripts/workshop_record.py --finalize 20261103-A-task --reviewed-by "Ada Example"

    -> Record: ai/records/20261103-A-task

--agent is the model that executed the work. When it is left out, the script reads it off the
running Claude Code or Codex session with `trace_record.py session` (the Codex desktop app
included); when no session can be read, pass the model id you were told you run as, and the
record says it is self-reported.

The person's words are stored exactly as they said them. Do not record anything the person
would not put in the repository: the record is tracked, and the partner and the instructor
read it. stdlib only; uses scripts/trace_record.py.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
RECORDS = ROOT / "ai" / "records"
STAGING = ROOT / "workspace" / "record-staging"
# The workshop's own vocabulary for a check row's kind. rc25 keeps no fixed list; the two
# check kinds `trace_record.py check` writes are here so a row it wrote reads the same.
CHECK_KINDS = ("agent-review", "build", "citation-check", "code-test", "platform-probe",
               "self-test", "person-check", "agent-check")
REFERENCES = ("path", "declared")
PY = pathlib.Path(sys.executable).name or "python"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_check(spec: str) -> dict:
    parts = [p.strip() for p in spec.split("|")]
    if len(parts) < 5:
        sys.exit(f"--check needs kind|runner|method|result|artifact, got {spec!r}")
    kind, runner, method, result, artifact = parts[:5]
    if kind not in CHECK_KINDS:
        sys.exit(f"check kind {kind!r} is not one of {', '.join(CHECK_KINDS)}")
    row = {"kind": kind, "runner": runner, "method": method, "result": result, "artifact": artifact}
    if len(parts) > 5 and parts[5]:
        row["candidate"] = parts[5]
    if len(parts) > 6 and parts[6]:
        row["criterion"] = parts[6]
    if len(parts) > 7 and parts[7]:
        row["limits"] = parts[7]
    if len(parts) > 8 and parts[8]:
        if parts[8] not in REFERENCES:
            sys.exit(f"check reference {parts[8]!r} is not one of {', '.join(REFERENCES)}")
        row["reference"] = parts[8]
    elif artifact.startswith(("http://", "https://")) or artifact == "none":
        row["reference"] = "declared"
    else:
        # A filename stays a filename even when it does not exist. The kit will
        # reject a missing explicit path during finalization rather than silently
        # turning weak evidence into a non-file declaration.
        row["reference"] = "path"
    return row


def session_agent(root: pathlib.Path) -> tuple[str | None, str]:
    """The model id the running agent session states, read by the kit, and the basis for it.

    `trace_record.py session --json` reads CLAUDE_CODE_SESSION_ID or CODEX_THREAD_ID and the
    transcript the CLI writes; the Codex desktop app sets CODEX_THREAD_ID like the CLI does.
    """
    tool = root / "scripts" / "trace_record.py"
    try:
        result = subprocess.run([sys.executable, str(tool), "session", "--json"], cwd=root,
                                text=True, capture_output=True, timeout=60)
        found = json.loads(result.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, "trace_record.py session could not be run"
    if found.get("model"):
        return found["model"], f"read off the {found.get('runner')} session's transcript by trace_record.py session"
    if found.get("ambiguous"):
        return None, f"trace_record.py session: ambiguous, {found.get('basis')}"
    return None, "trace_record.py session found no running Claude Code or Codex session"


def write_record_files(rec: pathlib.Path, record_id: str, by: str, agent: str,
                       prompts: list[str], summary: str, checks: list[dict],
                       when: dt.datetime, capture: str | None = None,
                       agent_basis: str | None = None) -> pathlib.Path:
    """Write a reviewable draft without claiming a person's disclosure review."""
    if rec.exists():
        sys.exit(f"{rec} exists; choose another --id")
    speaker = "human:" + re.sub(r"[^a-z0-9]+", "-", by.lower()).strip("-")
    turns = []
    for n, text in enumerate(prompts, 1):
        turns.append({"id": f"T{n}", "row": n, "timestamp": when.isoformat(timespec="seconds").replace("+00:00", "Z"),
                      "speaker": speaker, "speaker_kind": "human", "text": text,
                      "source": {"kind": "chat", "session": "the person's words to their agent, passed verbatim by the agent to workshop_record.py",
                                 "text_sha256": sha(text)}})
    evidence = {"record_id": record_id, "source_sha256": sha("\n".join(prompts)), "source_rows": len(prompts),
                "extractor": "scripts/workshop_record.py",
                "capture": capture or "verbatim, the person's words as said to their agent; not extracted from a transcript",
                "completeness": "only the words the person chose to record",
                "transcript_format": "workshop-paste", "execution_agents": [agent],
                "execution_agent_basis": agent_basis or "stated by the caller with --agent",
                "consent": {"third_party_review": "PENDING",
                            "note": "the input owner must inspect the complete draft before finalization"},
                "turns": turns}
    cited = " ".join(f"[T{n}]" for n in range(1, len(prompts) + 1))
    summary_md = (f"# {record_id}\n\n## Human direction\n\n- {cited} {by} directed the work; their words are in evidence.json.\n\n"
                  f"## Agent choices and execution\n\n- {summary.strip()} (executed by {agent})\n")
    rec.mkdir(parents=True)
    (rec / "evidence.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (rec / "summary.md").write_text(summary_md, encoding="utf-8")
    (rec / "checks.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in checks), encoding="utf-8")
    return rec


def run_tool(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    tool = root / "scripts" / "trace_record.py"
    result = subprocess.run([sys.executable, str(tool), *args], cwd=root, text=True, capture_output=True)
    if result.returncode != 0 or "FAIL" in result.stdout:
        sys.exit(f"trace_record.py {args[0]} failed:\n{result.stdout}{result.stderr}")
    return result


def draft_record(record_id: str, by: str, agent: str, prompts: list[str], summary: str,
                 checks: list[dict], when: dt.datetime | None = None,
                 capture: str | None = None, root: pathlib.Path | None = None,
                 agent_basis: str | None = None) -> pathlib.Path:
    """Write an ignored draft and its coverage manifest, without a disclosure receipt."""
    root = root or ROOT
    staging = root / "workspace" / "record-staging" / record_id
    if not re.match(r"^[0-9]{8}-[A-Za-z0-9][A-Za-z0-9-]*$", record_id):
        sys.exit("--id must look like YYYYMMDD-slug")
    if (root / "ai" / "records" / record_id).exists():
        sys.exit(f"ai/records/{record_id} exists; choose another --id, such as {record_id}-2")
    if not prompts or not any(p.strip() for p in prompts):
        sys.exit("at least one non-empty --prompt is required: the record is the human's words")
    if not summary.strip():
        sys.exit("--summary is required: what the agent chose and did")
    when = when or dt.datetime.now(dt.timezone.utc)
    write_record_files(staging, record_id, by, agent, prompts, summary, checks, when, capture, agent_basis)
    run_tool(root, "cover", str(staging.relative_to(root)))
    return staging


def finalize_record(record_id: str, reviewed_by: str, scope: str,
                    root: pathlib.Path | None = None) -> pathlib.Path:
    """Bind the named person's actual review, then promote and verify the draft."""
    root = root or ROOT
    staging = root / "workspace" / "record-staging" / record_id
    destination = root / "ai" / "records" / record_id
    if not staging.is_dir():
        sys.exit(f"no draft at {staging}; prepare it first")
    if destination.exists():
        sys.exit(f"{destination} exists; choose another --id")
    evidence_path = staging / "evidence.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence["consent"] = {"third_party_review": "cleared", "reviewed_by": reviewed_by,
                           "note": "the named reviewer inspected evidence.json, summary.md and checks.jsonl before finalization"}
    evidence_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    run_tool(root, "cover", str(staging.relative_to(root)))
    run_tool(root, "privacy-check", str(staging.relative_to(root)))
    run_tool(root, "publication-review", str(staging.relative_to(root)), "--by", reviewed_by, "--scope", scope)
    run_tool(root, "promote", str(staging.relative_to(root)), str(destination.relative_to(root)))
    run_tool(root, "verify", str(destination.relative_to(root)), "--strict")
    return destination


def build_record(record_id: str, by: str, agent: str, prompts: list[str], summary: str, checks: list[dict],
                 scope: str, when: dt.datetime | None = None, capture: str | None = None,
                 root: pathlib.Path | None = None) -> pathlib.Path:
    """Build a fixture record; the fixture builder is its disclosure reviewer."""
    root = root or ROOT
    draft_record(record_id, by, agent, prompts, summary, checks, when, capture, root,
                 agent_basis="the template builder's own identifier; fixture for the workshop")
    return finalize_record(record_id, agent, scope, root)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--id", help="record id, YYYYMMDD-slug, e.g. 20261103-A-task; the slug for the person's own task is task")
    ap.add_argument("--finalize", metavar="ID", help="finalize the ignored draft with this record id")
    ap.add_argument("--reviewed-by", help="person who inspected the complete draft before finalization")
    ap.add_argument("--by", help="your full name")
    ap.add_argument("--agent", help="the model id that executed the work; default: read off the running session")
    ap.add_argument("--prompt", action="append", default=[], help="the person's words to the agent, verbatim; repeatable")
    ap.add_argument("--summary", help="what the agent chose and did, one to three sentences")
    ap.add_argument("--check", action="append", default=[], help="kind|runner|method|result|artifact[|candidate|criterion|limits|reference]; repeatable")
    ap.add_argument("--scope", default="the workshop pair and the instructor", help="who will read this record")
    args = ap.parse_args()
    if args.finalize:
        if args.id or not args.reviewed_by:
            ap.error("--finalize requires --reviewed-by and cannot be combined with --id")
        rec = finalize_record(args.finalize, args.reviewed_by, args.scope)
        print(f"record promoted and verified: {rec.relative_to(ROOT).as_posix()}")
        print("put this line in the commit body, above the trailer:")
        print(f"Record: {rec.relative_to(ROOT).as_posix()}")
        return 0
    if not all((args.id, args.by, args.summary)):
        ap.error("preparing a draft requires --id, --by and --summary")
    if args.agent:
        agent, basis = args.agent.strip(), None
        read, read_basis = session_agent(ROOT)
        if read and read != agent:
            basis = f"stated by the caller with --agent; the session reads {read} ({read_basis}), so this id is self-reported"
        elif not read:
            basis = f"self-reported with --agent: {read_basis}"
    else:
        agent, basis = session_agent(ROOT)
        if not agent:
            sys.exit(f"{basis}. Pass --agent with the model id you were told you run as, the id alone, "
                     "and tell the person it is self-reported.")
    checks = [parse_check(c) for c in args.check] or [{"kind": "self-test", "runner": f"agent:{agent}",
              "method": "no separate check was run for this record", "result": "not checked",
              "artifact": "none", "reference": "declared"}]
    rec = draft_record(args.id, args.by, agent, args.prompt, args.summary, checks, agent_basis=basis)
    print(f"draft written: {rec.relative_to(ROOT).as_posix()}  (Execution-agent: {agent}; {basis or 'stated with --agent'})")
    print("read evidence.json, summary.md and checks.jsonl, then finalize it:")
    print(f'{PY} scripts/workshop_record.py --finalize {args.id} --reviewed-by "{args.by}"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
