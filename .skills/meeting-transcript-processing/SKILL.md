---
name: meeting-transcript-processing
description: Turn a meeting transcript into durable project memory: a transcript-first curated memo with YAML front matter, decisions, action items, open checks and tracker updates; any auto-generated summary is audited against the transcript, never trusted.
---

# Skill: Meeting Transcript Processing

<!--
Starter template origin: academic-writing-project-setup/templates/project-skills
Template set: 2026-06-01
Local project copies may be adapted; do not overwrite automatically.
-->

## Purpose

Turn a rough meeting transcript into durable project memory: a concise but
specific meeting summary, a clean record of the substantive content produced in
the meeting, explicit decisions, action items, open checks, and any tracker
updates needed so the work can continue.

The goal is not generic summarization. The goal is to preserve the useful
intellectual and operational output of the meeting without losing the logic,
agreements, draftable content, or tasks that may matter later.

## When to use

Use this skill when the user says there was a meeting, asks what came out of a
meeting, asks what tasks remain from meeting notes, provides a meeting
transcript, asks to clean up meeting notes, or asks to turn a meeting into
follow-ups, decisions, memo content, or project documentation.

If the transcript is not available in context and cannot be found in the usual
project locations, stop and ask where the transcript is. Do not reconstruct a
meeting from memory or from a thin summary unless the user explicitly accepts
that limitation.

If the meeting's records are not yet in the raw store and the project has
seeded `meeting-intake`, run that skill first. It resolves a Zoom recording, or
takes a transcript, summary, notes or chat file in any common format (an
emailed `.eml`, a Teams `.vtt` or `.docx`, pasted text), verifies its identity
and stages it into the raw store. This skill then takes over from the staged
paths.

## Procedure

### 1. Locate the meeting materials

Identify the meeting date and search likely project locations:

- `sources/memos/meetings-index.md` for whether the meeting is already processed
- `workspace/shared/meetings/raw/` for raw transcripts, audio notes, or chat exports
- `workspace/notes/` for imported notes or rough summaries
- `sources/memos/` for curated meeting summaries or decision memos
- `workspace/followups.md` for carry-forward tasks
- project-specific trackers, if the meeting discussed empirical or operational work

Use the transcript as the primary source. If a summary already exists, treat it
as a draft to audit against the transcript, not as ground truth.

If multiple plausible transcripts exist, choose the one matching the meeting
date/title and note the ambiguity. If no transcript is found, ask the user for
the transcript location before producing durable meeting memory.

Automatic transcription garbles proper names, especially surnames. Reconstruct
them from context, mark every reconstruction as an inference, and list the
unresolved ones as open questions. A garbled name must never reach a decision
table, a tracker, or a citation.

### 2. Preserve source boundaries

Keep raw transcripts, audio, video, and chat exports in untracked shared space
such as:

```text
workspace/shared/meetings/raw/
```

Write the cleaned meeting memory to a tracked analytical location unless the
project has a different convention:

```text
sources/memos/meeting_summary_YYYYMMDD.md
```

If the output is exploratory or not yet reviewed, use:

```text
workspace/sandbox/meeting_summary_YYYYMMDD.md
```

Do not edit manuscript files in `paper/` unless the user explicitly asks.

### 3. Read transcript-first

Make at least one full transcript pass before writing. Extract:

- topics discussed
- decisions and agreements
- action items, owners, due dates, and expected artifacts
- open questions and checks
- wording, framing, explanations, examples, or logic that could become report or manuscript content
- evidence, data, source, legal, empirical, or conceptual points that need later verification
- disagreements, uncertainties, or places where the transcript is unclear

Preserve the meeting's useful content, not every utterance. Compress repetition
and false starts, but do not drop a developed argument, agreed plan, important
caveat, or future-use phrasing just because it is not an action item.

### 4. Audit or create the summary

If a meeting summary exists:

1. Compare it against the transcript.
2. Keep correct material.
3. Add missing decisions, logic, draftable content, caveats, and tasks.
4. Remove or qualify claims not supported by the transcript.
5. Mark unresolved ambiguities rather than guessing.

If no summary exists, create one from the transcript.

### 5. Produce the cleaned meeting memory

Open with YAML front matter so the memo is retrievable without being read. The
schema and field rules live in `.skills/meeting-intake/SKILL.md` ("Memo front matter"); the
short form is:

```yaml
---
type: meeting-summary
date: 2026-07-08
topic: <short topic>
participants: [Name, Name]
sources:
  transcript: workspace/shared/meetings/raw/2026-07-08.txt
  summary: workspace/shared/meetings/raw/2026-07-08-zoom-summary.txt
  summary_origin: zoom
confidence: high
decisions: [D-20260708-01]
actions: [A-20260708-01]
tags: [tag, tag]
---
```

Name only the kinds that were staged (`transcript`, `transcript_original`,
`summary`, `notes`, `chat`). Older memos use `zoom_summary:`; leave them.

`confidence: high` requires that the full transcript was read. A memo built from
an auto-generated summary alone, or from a person's notes alone, is `medium-low`
at best, and must say why.

Then use this structure unless the project has a stronger convention:

```markdown
# Meeting Summary: YYYY-MM-DD [Short Topic]

## Source Materials

- Transcript: `path`
- Existing summary reviewed: `path` or `none found`
- Other checked files: `paths`
- Confidence: `high`, `medium`, or `low`, with one short reason

## Short Summary

One concise paragraph or 3-6 bullets capturing what the meeting was about and
what changed because of it.

## Substantive Meeting Output

### [Topic 1]

- What was discussed
- What logic, framing, or content was produced
- What was agreed, rejected, or left open
- Any wording or concepts that may be reusable later

### [Topic 2]

...

## Decisions and Agreements

| ID | Decision / agreement | Rationale from meeting | Status | Follow-up |
|---|---|---|---|---|

## Action Items

| ID | Owner | Task | Output / artifact | Due or timing | Status | Source basis |
|---|---|---|---|---|---|---|

## Open Questions and Checks

| ID | Question / check | Why it matters | Suggested next step |
|---|---|---|---|

## Tracker Updates Needed

- `workspace/followups.md`: additions or status changes
- empirical or project tracker: additions or status changes
- `DECISIONS.md`: decisions that appear locked enough to record
- `ai/workflow-log.md`: only if the session itself involved substantive AI work

## Verification Pass

- Transcript reviewed end-to-end: yes/no
- Existing summary audited against transcript: yes/no/not applicable
- Action items checked for owner, artifact, and status: yes/no
- Decisions separated from open questions: yes/no
- Reusable meeting content preserved, not only summarized: yes/no
- Uncertain or inaudible points marked rather than inferred: yes/no
```


### 5b. Rebuild the meetings index

After the memo is written, regenerate the retrieval index from front matter:

```bash
python3 scripts/meeting_intake.py index
```

`meeting_intake.py` indexes only `meeting_summary_*.md`, which is why the memo
takes that name. Do not hand-edit `sources/memos/meetings-index.md`. Memos that
predate the front-matter convention appear under `Awaiting front matter`; add
front matter to an old memo when you next have reason to touch it, rather than
backfilling in bulk.

### 6. Update live trackers when appropriate

After the cleaned document is drafted, update the project memory layer only for
items that clearly belong there:

- add or update cross-cutting tasks in `workspace/followups.md`
- add empirical tasks to the empirical tracker, if the project has one
- add locked methodological, conceptual, or project-design decisions to
  `DECISIONS.md` or the relevant project decision log
- leave raw transcript materials in shared/untracked space

Do not silently convert every discussion point into a task. A task needs an
owner or responsible party, an action verb, and a plausible output or next
artifact.

### 7. Do one revision pass before finishing

Before reporting completion, compare the cleaned meeting memory back to the
transcript and any existing summary. Revise once for:

- missing agreed tasks or decisions
- summary statements that are too vague to be useful later
- lost reasoning, framing, or draftable content
- overconfident statements where the transcript was uncertain
- action items without owners, outputs, or status
- tracker updates that were promised but not made

Record the result in the `Verification Pass` section.

## Output format

Return:

1. the path to the cleaned meeting memory document
2. a short list of tracker updates made
3. any transcript gaps, ambiguities, or verification limits
4. the remaining action items, if the user asked for tasks

For a task-audit request, lead with what remains outstanding, then briefly say
what appears complete and cite the meeting memory/tracker files used.

## Notes

- Preserve useful content without producing a verbatim transcript.
- Keep direct quotes short and only when wording itself matters.
- Mark uncertainty explicitly.
- Do not let an existing summary hide missing meeting content. An auto-generated
  summary reliably keeps the plan and loses the reasoning behind it, the
  disagreement that produced it, and the robustness checks and framing principles
  that are often the reusable part of the meeting.
- Prefer durable analytical records in `sources/memos/` for meeting outcomes
  that may later feed the manuscript, report, or project decisions.
- Where `meeting-intake` is seeded, it owns acquisition and filing and this
  skill owns interpretation. Retrieval starts at `sources/memos/meetings-index.md`,
  not at the raw transcript.

## Hand the run to the record

Read `ai/SKILL-RUN-CONTRACT.md` and record the run in the session trace record rather than in a parallel log.

Write one check row with `procedure` set to `meeting-transcript-processing` and `procedure_version` set to the value `python3 scripts/trace_record.py procedure-version meeting-transcript-processing` reads off this file.
The `candidate` is the staged transcript and its digest, with any summary, notes or chat read beside it, identified by the meeting's date and topic.
The `criterion` is the transcript-first audit as the `Verification Pass` records it: the transcript read end to end, any existing summary checked against it, action items carrying an owner, an artifact and a status, decisions kept apart from open questions, and reconstructed names marked as inferences.
The `artifact` is the curated memo, at its tracked `sources/memos/` path or the sandbox path while the result is exploratory, together with the tracker updates made.
The `limits` are the memo's own `confidence` value with its reason, inaudible or garbled passages, proper names left unresolved, and tracker updates identified but not made.

The memo is a tracked judgment and not an accepted one.
Where the audit covers work this repository has committed, it is advisory model review, recorded with `python3 scripts/trace_record.py accept --agent` over the commits examined, never acceptance.

When a finding enters correction work, such as a decision the transcript does not support, open it with `python3 scripts/defect_ledger.py open --label ... --severity ... --quote ... --source <file>` and carry the returned ledger id in `defect_ids`.
A `D-`, `A-` or open-question id in the memo identifies a meeting item and is not a ledger id.
