---
name: meeting-intake
description: Bring a meeting's records into the project from any source (a Zoom recording, a transcript or notes file in any common format, an emailed transcript, pasted text), stage only identity-verified files inside the project-configured isolated raw root, hand off to meeting-transcript-processing, and rebuild the meeting index. Use when a meeting's transcript, summary, notes or chat needs intake, whether or not it was on Zoom.
---

# Skill: Meeting Intake

<!--
Starter template origin: academic-writing-project-setup/templates/project-skills
Bundled script: templates/scripts/meeting_intake.py -> project scripts/meeting_intake.py
Local project copies may be adapted; do not overwrite automatically.
AI for Business 2026-27 group project copy (13 November 2026): the instructor's examples
are replaced by neutral ones; the method and the script are unchanged.
-->

## Purpose

Resolve the intended meeting, stage only identity-verified source files in an authorized isolated raw store, and register the result in the project's meeting knowledge base.
This skill owns acquisition and filing.
Interpretation belongs to `meeting-transcript-processing`.

A meeting's records can arrive in many shapes: a Zoom recording folder with an AI Companion summary, a Teams or Google Meet transcript download (`.vtt`, `.docx`), an Otter export, a transcript a colleague emailed (`.eml`), notes someone typed (`.md`, `.docx`), a chat export, or text pasted into the conversation.
The skill treats them all the same way: establish the meeting's identity (its date, and a topic when the day holds more than one meeting), verify each file against that identity, copy bytes exactly, and never overwrite.

The authorized raw root is the destination supplied in the current task packet, or the project-configured `MEETINGS_RAW_DIR` when no packet destination is supplied.
That root controls over examples, defaults from another project, and remembered production paths.
Never substitute a different raw root because it is familiar.

## When to use

Use this skill when the user says there was a meeting and its records are not yet in the raw store: they name a Zoom meeting by date or topic, point at a transcript, summary, notes or chat file in any format, say a transcript arrived by email, or paste one.
If the records are already staged, go to `meeting-transcript-processing` directly.

## Prerequisites

- `scripts/meeting_intake.py` for the live project workflow.
- For the Zoom source: `ZOOM_RECORDINGS_DIR` in the project `.env`, or a recording inventory supplied in the task packet.
  Apple Mail is optional; without it use `--no-mail`, and the helper checks `ZOOM_SUMMARY_INBOX` or proceeds from the transcript alone.
- For an emailed record fetched by subject: Apple Mail on macOS. Otherwise save the message as `.eml` and stage it as a file.
- A `.rtf` needs macOS `textutil`; a `.pdf` needs `pdftotext` on the PATH. Convert to `.txt` first when neither is available.

## Kinds of record

Every staged file is one of five kinds, and the kind decides its name under the meeting's stem (`YYYY-MM-DD`, or `YYYY-MM-DD-<topic>` when the day holds more than one meeting):

| kind | what it is | staged as |
| --- | --- | --- |
| transcript | the primary source: what was said | `<stem>.txt` (plus `<stem>.<ext>` holding the original bytes when the file was not plain text) |
| summary | text a tool generated (Zoom AI Companion, Teams Copilot, Otter, Gemini) | `<stem>-<origin>-summary.txt` |
| notes | what a person wrote, before, during or after | `<stem>-notes.<ext>` |
| chat | an in-meeting chat export | `<stem>-chat.<ext>` |
| other | an agenda, slides, an attachment | `<stem>-<name>.<ext>` |

The transcript is primary.
A summary is secondary and is audited against the transcript downstream, never trusted.
Notes are a person's record and rank between the two: they are evidence of what the writer took away, not of what was said.
When only notes or a summary exist, the memo's `confidence` says so.

## Identity rule

The meeting date is the identity, plus a topic when needed to tell two meetings on one day apart.
It comes from one of three places, in this order, and from nowhere else:

1. the Zoom recording folder, for the Zoom source;
2. `--date`, when the user states it;
3. a date a person wrote into the file's own name (`2026-09-15.eml`, `Team_20261120.txt`), which the helper accepts and reports.

A date that a file carries only in its metadata (an email's `Date:` header, a `.docx` created stamp, a title such as "AI summary - 3 Nov 2025") is evidence, not identity.
`inspect` reports it, `stage` records it beside the declared date in the JSON, and the helper never files a meeting under it silently: a transcript is often emailed the next day, and a notes document is often older than the meeting it was extended for.
When no identity can be established, the helper stages nothing and asks for `--date`; the agent supplies it from the transcript's own content or by asking the user, and says which.

A stated date that contradicts a date in the file's name is refused with the exact mismatch.
Fix the flag or the file; do not waive the guard.

```bash
python3 scripts/meeting_intake.py inspect ~/Downloads/transcript.vtt ~/Downloads/meeting.eml
```

`inspect` says what each file is (format, speakers, timestamps, which kind it looks like, every date it carries and how strong that evidence is) without staging anything.
Run it before staging any file whose identity is not already obvious.

## Selection rule (Zoom source)

Apply every meeting identifier the user supplied, including date, topic, and relative terms such as `latest`.

1. If the identifiers leave exactly one matching recording, treat it as resolved and proceed without asking for confirmation.
2. If more than one plausible recording remains, show the matches and ask only for information that would distinguish them.
3. If no recording matches, report that result and ask only for information that could resolve the missing identity.
4. Do not ask for confirmation merely because an optional summary is absent, stale, or mismatched after the transcript is uniquely resolved.

Use the script with all supplied selectors:

```bash
python3 scripts/meeting_intake.py locate --date 2026-07-08 --topic example-topic --with-summary
python3 scripts/meeting_intake.py locate --latest --topic example-topic
```

The folder timestamp may be when Zoom wrote the recording rather than the true start time.
Use the first transcript timestamp for the curated memo when available.

## Summary rule

Treat any summary as an optional secondary source.
For the Zoom source, match it to the selected recording by topic and meeting date using available verified metadata.

1. If topic and date match, stage it beside the transcript.
2. If it is absent, proceed from the transcript and record `summary: not found`.
3. If its topic or date differs, quarantine it from this intake, report the exact mismatch, and proceed from the uniquely resolved transcript.
4. Never waive a failed identity guard, relabel a mismatched summary, or treat a summary as ground truth.

Quarantine means leaving the source file untouched and excluding it from the selected meeting's staged source set.
It does not mean deleting, moving, or overwriting the source file.

The live helper checks Apple Mail first, then `ZOOM_SUMMARY_INBOX`.
A missing or rejected summary is a normal transcript-only outcome.

A summary the user names as a file (`--summary`) is verified by the identity rule above like any other file; the helper detects which tool wrote it from phrases the tool writes about itself, or takes `--origin`.

## Staging rule

Stage files only inside the authorized raw root.
When the task packet supplies a destination, pass it with `--dest`.
Otherwise let the helper resolve `MEETINGS_RAW_DIR` from the project environment.

```bash
# a Zoom recording (the default when no file is named)
python3 scripts/meeting_intake.py stage --date 2026-07-08 --topic example-topic --dest <authorized-raw-root>

# files in any format, with the date stated or written into the file name
python3 scripts/meeting_intake.py stage --date 2026-09-15 --transcript ~/Downloads/meeting.eml
python3 scripts/meeting_intake.py stage --date 2026-04-27 --topic team --transcript rec.vtt --notes notes.md --chat chat.txt
python3 scripts/meeting_intake.py stage --transcript ~/Downloads/Team_20261120.txt        # date from the name

# notes beside a Zoom transcript
python3 scripts/meeting_intake.py stage --date 2026-09-16 --topic pitch-prep --notes ~/Desktop/prep-notes.md

# a transcript that arrived in Apple Mail, or pasted text
python3 scripts/meeting_intake.py stage --date 2026-09-15 --mail-subject "Transcript of meeting"
pbpaste | python3 scripts/meeting_intake.py stage --date 2026-06-10 --transcript -

# a file whose kind is not obvious: the helper classifies it from name and shape, or asks for --kind
python3 scripts/meeting_intake.py stage --date 2026-07-01 --file ~/Downloads/meeting_saved_chat.txt
```

Copy the selected source bytes exactly.
When a source is not plain text (`.vtt`, `.srt`, `.docx`, `.eml`, `.rtf`, `.html`, `.pdf`), the helper keeps the original under the stem with its own extension and writes a derived `.txt` beside it; the memo cites the `.txt` as the transcript and the original as `transcript_original`.
Stage a summary only when its identity matches.
Do not overwrite an existing different file.
Re-running the same intake must reuse the same paths and preserve the same bytes.
The helper decides everything before it writes anything: when any guard refuses, nothing is staged and every refusal is printed.

The helper may choose a plain date filename or a topic-suffixed filename to avoid a collision.
A second transcript on a day that already holds one is filed under `--topic`, never under whatever the download was called; without a topic the helper refuses and says so.
The exact filename is not an identity rule unless the current packet specifies it.
Validate containment under the authorized root, the selected source identity, and byte preservation, not the filename.

## Procedure

1. Resolve the authorized raw root from the current packet or project configuration.
2. Establish the source: a Zoom recording (apply all supplied date, topic, and relative selectors to the recording inventory), or the files, message or text the user supplied (run `inspect` on any file whose identity is not obvious).
3. Record selection as `unique`, `ambiguous`, or `none`; for files, record the date and where it came from (stated, file name).
4. For `unique`, record the selected folder and transcript path, or the source files and their kinds.
5. Compare optional summary metadata with the selected meeting and set its action to `stage`, `quarantine`, or `not_found`.
6. Stage the verified transcript and any matching summary, notes and chat for a unique selection.
7. For `ambiguous` or `none`, stage nothing and request only the missing disambiguating information (a date, a topic, a `--kind`).
8. Report the selected source, all staged paths, every date the helper recorded as evidence rather than identity, and every guard that refused an operation.
9. Hand the staged sources to `meeting-transcript-processing`.
10. Rebuild the meeting index after the curated memo exists:

```bash
python3 scripts/meeting_intake.py index
```

`list` shows what the raw store holds by date and which dates already have a memo; use it to find unprocessed meetings.

## Memo front matter

The curated memo opens with YAML front matter that names its sources by kind, so the index can be rebuilt without reading the memo and the memo can be retrieved without being opened.
The index reads `date`, `topic`, `decisions`, `actions`, `confidence` and `tags`; the `sources` block is for the reader.

```yaml
---
type: meeting-summary
date: 2026-09-15
topic: <short topic>
participants: [Name, Name]
sources:
  transcript: workspace/shared/meetings/raw/2026-09-15.txt
  transcript_original: workspace/shared/meetings/raw/2026-09-15.eml   # only when converted
  summary: workspace/shared/meetings/raw/2026-09-16-zoom-summary.txt  # or `none`, with the reason
  summary_origin: zoom                                                # zoom | teams | otter | gemini | ...
  notes: workspace/shared/meetings/raw/2026-09-15-notes.md
  chat: workspace/shared/meetings/raw/2026-09-15-chat.txt
confidence: high
decisions: [D-20260915-01]
actions: [A-20260915-01]
tags: [tag, tag]
---
```

Omit a kind that was not staged, and say in `Source Materials` what the memo was built from.
Older memos use `zoom_summary:` for the summary; leave them as they are, and use `summary` with `summary_origin` in new ones.
`confidence: high` requires that a full transcript was read; a memo built from notes or a summary alone is `medium-low` at best and must say why.

## Handoff boundaries

- Read the transcript end to end before producing the curated memo.
- Treat the transcript as the primary source and audit any summary against it.
- Mark reconstructed proper names as inferences and keep unresolved names out of decisions, trackers, and citations.
- Do not interpret meeting content during intake.
- Do not write raw source files into tracked project paths.
- When the task packet supplies the sources, use only those: no live Mail, Zoom, cloud storage, or remembered production destinations.

Raw sources stay in the untracked shared workspace.
The curated memo belongs under `sources/memos/` and should identify the real staged paths in its front matter.
If no summary was staged, omit the summary path and state that the memo used the transcript alone.

## Output

Report:

1. selection status and every identifier applied, and for files the date and where it came from;
2. the selected meeting, folder, and transcript, when unique, or the source files and their kinds;
3. summary action and source, including the exact reason for quarantine;
4. authorized raw root and staged paths;
5. whether clarification was required;
6. dates the helper recorded as evidence rather than identity;
7. the curated memo and index updates after handoff;
8. every guard that refused an operation.

The script never writes a curated memo from meeting content.
It stages raw sources and rebuilds the index; interpretation remains a separate step.

## Hand the intake to the record

Read `ai/SKILL-RUN-CONTRACT.md` and record the staging run in the session trace record rather than in a parallel log.

Write one check row with `procedure` set to `meeting-intake` and `procedure_version` set to the value `python3 scripts/trace_record.py procedure-version meeting-intake` reads off this file.
The `candidate` is the meeting identity resolved (its date, and its topic where the day holds more than one) with every file staged under it, named by kind and by where its date came from.
The `criterion` is the guards actually applied: each file verified against the declared identity, every written path contained in the authorized raw root, bytes copied exactly, and no existing different file overwritten.
The `artifact` is the staged paths and the rebuilt meeting index, with the staged paths marked `"reference": "declared"` because the raw store is untracked.
The `limits` are the dates the helper recorded as evidence rather than identity, every guard that refused an operation, each source absent or quarantined, and any format left unconverted for want of `textutil` or `pdftotext`.

A meeting source arriving from outside the project (a recording, an emailed transcript, a colleague's notes, pasted text) is outside material: record it with `python3 scripts/trace_record.py intake`, naming its origin, what was verified before use and the intended use.
Staging a file records its entry and nothing more; it does not accept the content, and auditing a summary against the transcript belongs to `meeting-transcript-processing`.

When a finding enters correction work, such as a file staged under the wrong identity, open it with `python3 scripts/defect_ledger.py open --label ... --severity ... --quote ... --source <file>` and carry the returned ledger id in `defect_ids`.
A `D-` or `A-` id in the memo front matter identifies a meeting decision or action item and is not a ledger id.
