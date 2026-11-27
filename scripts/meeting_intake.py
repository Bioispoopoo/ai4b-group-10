#!/usr/bin/env python3
"""Resolve, stage, and index meeting records from any source.

Companion script for `.skills/meeting-intake.md`. It does the mechanical work
so the agent can spend its attention on the transcript:

  locate   (Zoom) find the recording folder for a date/topic, its transcript
           file, and the matching "Meeting assets ... are ready!" summary email
  inspect  read one or more files and report what they are (format, speakers,
           timestamps, the dates they carry, which kind of record they look
           like), without staging anything
  stage    copy meeting sources into the raw store without overwriting anything.
           The sources can be a Zoom recording (--date/--topic/--latest), files
           you name (--transcript, --summary, --notes, --chat, --file), a message
           in Apple Mail (--mail-subject), or pasted text (--transcript -)
  list     what the raw store holds, by meeting date, and which dates a curated
           memo already covers
  index    rebuild a retrievable index of curated meeting memos from their
           YAML front matter

Every staged file lands under one stem, `YYYY-MM-DD` or `YYYY-MM-DD-<topic>`:

  <stem>.txt                     transcript (plain text)
  <stem>.<ext>                   the transcript's original bytes when it was
                                 not plain text (.vtt, .docx, .eml, ...), with
                                 the derived <stem>.txt beside it
  <stem>-<origin>-summary.txt    an auto-generated summary (zoom, teams, otter, ...)
  <stem>-notes.<ext>             notes a person wrote
  <stem>-chat.<ext>              an in-meeting chat export
  <stem>-<name>.<ext>            anything else

The meeting date is the identity. It comes from --date, from a Zoom folder, or
from a date written into the file's own name; a date found only in an email
header or document metadata is reported and never used silently.

The Zoom summary email is read from Apple Mail through AppleScript. Mail must be
running or launchable, and the first run may raise a macOS automation prompt.
If Mail yields nothing, the script falls back to scanning the download inbox for
a manually exported `.rtf`/`.eml`/`.txt` copy.

Configuration (environment, or the project `.env`):

  MEETINGS_RAW_DIR      raw store, untracked (default: workspace/shared/meetings/raw)
  MEETINGS_MEMO_DIR     curated memos, tracked (default: sources/memos)
  ZOOM_RECORDINGS_DIR   where Zoom writes per-meeting folders
                        (default: ~/Documents/Zoom)
  ZOOM_SUMMARY_INBOX    extra directory to scan for exported Zoom summaries
                        (default: ~/Downloads)

Examples:

  python scripts/meeting_intake.py locate --latest --topic team-meeting
  python scripts/meeting_intake.py stage --date 2026-07-08 --topic team-meeting
  python scripts/meeting_intake.py inspect ~/Downloads/transcript.vtt
  python scripts/meeting_intake.py stage --date 2026-09-15 --transcript ~/Downloads/meeting.eml
  python scripts/meeting_intake.py stage --date 2026-09-15 --topic case --transcript rec.vtt --notes notes.md
  python scripts/meeting_intake.py stage --date 2026-09-15 --mail-subject "Transcript of meeting"
  python scripts/meeting_intake.py list
  python scripts/meeting_intake.py index
"""

from __future__ import annotations

import argparse
import email
import email.policy
import filecmp
import html
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import date as Date
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FOLDER_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2})\.(\d{2})\.(\d{2}) (.+)$")
MEMO_RE = re.compile(r"^meeting_summary_(\d{4})(\d{2})(\d{2})\.md$")
SUMMARY_SUBJECT_PREFIX = "Meeting assets for"

# Zoom's boilerplate footer carries no meeting content.
FOOTER_MARKERS = ("View in Zoom", "Thank you for choosing Zoom")

KINDS = ("transcript", "summary", "notes", "chat", "other")
PLAIN_SUFFIXES = {".txt", ".text", ".md", ".markdown", ".log"}
CONVERTIBLE_SUFFIXES = {".vtt", ".srt", ".docx", ".eml", ".rtf", ".html", ".htm", ".pdf"}

# Which tool produced a record, read from phrases a tool writes about itself
# (never from a product merely mentioned in the conversation). Hints only.
VENDOR_HINTS = (
    ("zoom", ("Meeting assets for", "AI Companion", "Zoom in-meeting chat", "View in Zoom")),
    ("teams", ("Microsoft Teams", "Copilot", "Meeting recap", "Teams meeting")),
    ("otter", ("Otter.ai", "otter.ai")),
    ("gemini", ("Notes by Gemini", "Gemini took notes", "Google Meet")),
    ("granola", ("Granola",)),
    ("fireflies", ("Fireflies.ai",)),
    ("fathom", ("Fathom AI",)),
)


# --------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------


def load_dotenv(path: Path) -> dict[str, str]:
    """Read simple KEY=VALUE lines. Missing file is not an error."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(errors="replace").splitlines():
        match = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
        if not match or line.lstrip().startswith("#"):
            continue
        values[match.group(1)] = match.group(2).strip().strip('"').strip("'")
    return values


def setting(name: str, default: str) -> str:
    if name in os.environ:
        return os.environ[name]
    return load_dotenv(ROOT / ".env").get(name, default)


def zoom_root() -> Path:
    return Path(setting("ZOOM_RECORDINGS_DIR", "~/Documents/Zoom")).expanduser()


def raw_dir() -> Path:
    value = setting("MEETINGS_RAW_DIR", "workspace/shared/meetings/raw")
    path = Path(value).expanduser()
    return path if path.is_absolute() else ROOT / path


def memo_dir() -> Path:
    value = setting("MEETINGS_MEMO_DIR", "sources/memos")
    path = Path(value).expanduser()
    return path if path.is_absolute() else ROOT / path


def summary_inbox() -> Path:
    return Path(setting("ZOOM_SUMMARY_INBOX", "~/Downloads")).expanduser()


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "meeting"


def display(path: Path) -> str:
    """Repo-relative when the path is inside the repo, absolute otherwise."""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


# --------------------------------------------------------------------------
# reading records of any format
# --------------------------------------------------------------------------


@dataclass
class Extract:
    """What a file says, in plain text, plus what it says about itself."""

    text: str
    format: str  # plain | vtt | srt | docx | eml | rtf | html | pdf
    derived: bool  # True when `text` is a conversion rather than the file's own bytes
    timestamps: str = "none"  # clock | offset | none
    subject: str | None = None
    sender: str | None = None
    header_date: Date | None = None  # email Date: header
    metadata_date: Date | None = None  # docx dcterms:created
    attachments: list[tuple[str, bytes]] = field(default_factory=list)
    note: str | None = None


class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _HTMLText()
    parser.feed(markup)
    text = html.unescape("".join(parser.parts))
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


_CUE_TIME = re.compile(r"(\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}\s+-->\s+(\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}")
_VOICE = re.compile(r"<v\s+([^>]+)>(.*?)(?:</v>|$)", re.S)
_TAG = re.compile(r"<[^>]+>")


def cues_to_text(raw: str) -> str:
    """Turn WebVTT or SRT cues into `[HH:MM:SS] Speaker: text` turns.

    Consecutive cues from the same speaker are merged, so a transcript reads
    as turns rather than as subtitle fragments. Times are offsets into the
    recording, which the header line says.
    """
    lines = raw.replace("\r\n", "\n").split("\n")
    turns: list[tuple[str, str | None, str]] = []  # (start, speaker, text)
    i = 0
    while i < len(lines):
        match = _CUE_TIME.search(lines[i])
        if not match:
            i += 1
            continue
        start = match.group(0).split("-->")[0].strip().replace(",", ".")
        start = start.split(".")[0]
        if start.count(":") == 1:
            start = "00:" + start
        i += 1
        body: list[str] = []
        while i < len(lines) and lines[i].strip():
            body.append(lines[i].strip())
            i += 1
        payload = " ".join(body)
        speaker: str | None = None
        voice = _VOICE.search(payload)
        if voice:
            speaker = voice.group(1).strip()
            payload = _TAG.sub("", voice.group(2))
        else:
            payload = _TAG.sub("", payload)
            named = re.match(r"([^:]{1,60}):\s+(.*)", payload)
            if named:
                speaker, payload = named.group(1).strip(), named.group(2)
        payload = html.unescape(payload).strip()
        if not payload:
            continue
        if turns and turns[-1][1] == speaker and speaker is not None:
            turns[-1] = (turns[-1][0], speaker, turns[-1][2] + " " + payload)
        else:
            turns.append((start, speaker, payload))
    out = ["(times are offsets into the recording)", ""]
    for start, speaker, text in turns:
        out.append(f"[{start}] {speaker}: {text}" if speaker else f"[{start}] {text}")
    return "\n".join(out).rstrip() + "\n"


def docx_to_text(data: bytes, path: Path) -> tuple[str, Date | None]:
    """Paragraph text from word/document.xml, and the created date from core.xml."""
    try:
        with zipfile.ZipFile(path) as archive:
            document = archive.read("word/document.xml").decode("utf-8", "replace")
            core = ""
            if "docProps/core.xml" in archive.namelist():
                core = archive.read("docProps/core.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError(f"not a readable .docx: {exc}") from exc
    paragraphs = []
    for para in re.findall(r"<w:p[ >].*?</w:p>", document, flags=re.S):
        para = re.sub(r"<w:tab/>", "\t", para)
        para = re.sub(r"<w:br[^>]*/>", "\n", para)
        text = "".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", para))
        paragraphs.append(html.unescape(text))
    created = None
    match = re.search(r"<dcterms:created[^>]*>(\d{4}-\d{2}-\d{2})", core)
    if match:
        try:
            created = Date.fromisoformat(match.group(1))
        except ValueError:
            created = None
    return "\n".join(paragraphs).strip() + "\n", created


def eml_to_extract(data: bytes) -> Extract:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    body = msg.get_body(preferencelist=("plain", "html"))
    text = ""
    if body is not None:
        content = body.get_content()
        text = html_to_text(content) if body.get_content_type() == "text/html" else content
    header_date = None
    if msg["date"]:
        try:
            header_date = email.utils.parsedate_to_datetime(msg["date"]).date()
        except (TypeError, ValueError):
            header_date = None
    attachments = []
    for part in msg.iter_attachments():
        name = part.get_filename()
        payload = part.get_payload(decode=True)
        if name and payload:
            attachments.append((name, payload))
    subject = (msg["subject"] or "").strip() or None
    sender = (msg["from"] or "").strip() or None
    head = [f"Subject: {subject or ''}", f"From: {sender or ''}", f"Date: {msg['date'] or ''}"]
    return Extract(
        text="\n".join(head) + "\n\n" + text.strip() + "\n",
        format="eml",
        derived=True,
        subject=subject,
        sender=sender,
        header_date=header_date,
        attachments=attachments,
    )


def extract_file(path: Path) -> Extract:
    """Plain text for any supported record. Raises ValueError when it cannot."""
    suffix = path.suffix.lower()
    data = path.read_bytes()
    if suffix in PLAIN_SUFFIXES or suffix == "":
        text = data.decode("utf-8-sig", errors="replace")
        return Extract(text=text, format="plain", derived=False, timestamps=timestamp_kind(text))
    if suffix in (".vtt", ".srt"):
        text = cues_to_text(data.decode("utf-8-sig", errors="replace"))
        return Extract(text=text, format=suffix[1:], derived=True, timestamps="offset")
    if suffix == ".docx":
        text, created = docx_to_text(data, path)
        return Extract(text=text, format="docx", derived=True, timestamps=timestamp_kind(text), metadata_date=created)
    if suffix == ".eml":
        extract = eml_to_extract(data)
        extract.timestamps = timestamp_kind(extract.text)
        return extract
    if suffix in (".html", ".htm"):
        text = html_to_text(data.decode("utf-8-sig", errors="replace"))
        return Extract(text=text, format="html", derived=True, timestamps=timestamp_kind(text))
    if suffix == ".rtf":
        if shutil.which("textutil") is None:
            raise ValueError("an .rtf needs macOS textutil; convert it to .txt first")
        converted = subprocess.run(
            ["textutil", "-convert", "txt", "-stdout", str(path)], capture_output=True, text=True
        )
        if converted.returncode != 0:
            raise ValueError(f"textutil could not convert {path.name}")
        return Extract(text=converted.stdout, format="rtf", derived=True, timestamps=timestamp_kind(converted.stdout))
    if suffix == ".pdf":
        if shutil.which("pdftotext") is None:
            raise ValueError("a .pdf needs pdftotext on PATH; convert it to .txt first")
        converted = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True
        )
        if converted.returncode != 0:
            raise ValueError(f"pdftotext could not read {path.name}")
        return Extract(text=converted.stdout, format="pdf", derived=True, timestamps=timestamp_kind(converted.stdout))
    raise ValueError(f"unsupported file type {suffix!r}; convert it to .txt first")


_CLOCK = re.compile(r"(?m)(?:^|[\[\s(])(\d{1,2}):(\d{2}):(\d{2})(?:[\]\s)]|$)")


def _without_headers(text: str) -> str:
    """The text minus email header lines, whose times are not meeting times."""
    return "\n".join(
        line for line in text.splitlines()
        if not line.lower().startswith(("subject:", "from:", "date:", "to:"))
    )


def timestamp_kind(text: str) -> str:
    if text.startswith("(times are offsets"):
        return "offset"
    return "clock" if _CLOCK.search(_without_headers(text[:20000])) else "none"


def first_timestamp(text: str) -> str | None:
    """The first clock time in the body, skipping any email header block."""
    match = _CLOCK.search(_without_headers(text))
    if not match:
        return None
    hh, mm, ss = match.groups()
    return f"{int(hh):02d}:{mm}:{ss}"


_SPEAKER_PATTERNS = (
    re.compile(r"(?m)^\[([^\]\n]{1,60})\]\s+\d{1,2}:\d{2}"),  # Teams: [Name] 16:25:27
    re.compile(r"(?m)^(?:\[\d{2}:\d{2}:\d{2}\]\s+)?([A-Z][^:\n]{0,59}):\s+\S"),  # Name: text
    re.compile(r"(?m)^([A-Z][^\n]{0,59}?)\s{2,}\d{1,2}:\d{2}\s*$"),  # Otter: Name  0:00
)


def speakers(text: str, limit: int = 8, *, min_turns: int = 6, min_share: float = 0.15) -> list[str]:
    """The most frequent speaker labels, from whichever layout the text uses.

    A label counts when it opens at least two turns. The layout counts when it
    yields `min_turns` turns that make up `min_share` of the non-empty lines:
    in a conversation, turns are most of the lines; in a notes document, the
    `Idea:` and `Experiment:` headings that look like labels are a few percent.
    """
    body = _without_headers(text)
    lines = max(1, sum(1 for line in body.splitlines() if line.strip()))
    best: dict[str, int] = {}
    for pattern in _SPEAKER_PATTERNS:
        counts: dict[str, int] = {}
        for match in pattern.finditer(body):
            name = match.group(1).strip()
            if len(name.split()) > 6:
                continue
            counts[name] = counts.get(name, 0) + 1
        counts = {k: v for k, v in counts.items() if v >= 2}
        total = sum(counts.values())
        if total >= min_turns and total / lines >= min_share and total > sum(best.values()):
            best = counts
    return [name for name, _ in sorted(best.items(), key=lambda kv: -kv[1])[:limit]]


def vendor_hints(text: str, name: str = "") -> list[str]:
    haystack = text[:4000] + " " + name
    return [vendor for vendor, needles in VENDOR_HINTS if any(n in haystack for n in needles)]


# --------------------------------------------------------------------------
# what date a record carries
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class DateEvidence:
    date: Date
    origin: str  # filename | email-header | docx-created | content
    strength: str  # strong | weak


def _valid(y: int, m: int, d: int) -> Date | None:
    try:
        return Date(y, m, d)
    except ValueError:
        return None


def filename_date(name: str) -> Date | None:
    """A date a person wrote into the file name. Ambiguous digit runs yield nothing."""
    match = re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", name)
    if match:
        return _valid(*(int(g) for g in match.groups()))
    match = re.search(r"(?<!\d)(\d{8})(?!\d)", name)
    if not match:
        return None
    digits = match.group(1)
    as_ymd = _valid(int(digits[:4]), int(digits[4:6]), int(digits[6:]))
    as_dmy = _valid(int(digits[4:]), int(digits[2:4]), int(digits[:2]))
    plausible = [d for d in (as_ymd, as_dmy) if d and 2000 <= d.year <= 2100]
    return plausible[0] if len(plausible) == 1 else None


MONTHS = {
    m.lower(): i
    for i, m in enumerate(
        "January February March April May June July August September October "
        "November December".split(),
        start=1,
    )
}
_CONTENT_DATE = re.compile(
    r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)|(?<!\d)(\d{1,2})\s+([A-Z][a-z]+)\.?\s+(\d{4})"
)


def content_date(text: str) -> Date | None:
    """A date written in the opening lines (a title such as 'AI summary - 3 Nov 2025')."""
    for line in text.splitlines()[:12]:
        if line.lower().startswith("date:"):
            continue  # an email header, handled elsewhere
        match = _CONTENT_DATE.search(line)
        if not match:
            continue
        if match.group(1):
            return _valid(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        month = match.group(5).lower()
        full = next((v for k, v in MONTHS.items() if k.startswith(month[:3])), None)
        if full:
            return _valid(int(match.group(6)), full, int(match.group(4)))
    return None


def date_evidence(path: Path | None, extract: Extract) -> list[DateEvidence]:
    found: list[DateEvidence] = []
    if path is not None:
        named = filename_date(path.name)
        if named:
            found.append(DateEvidence(named, "filename", "strong"))
    if extract.header_date:
        found.append(DateEvidence(extract.header_date, "email-header", "weak"))
    if extract.metadata_date:
        found.append(DateEvidence(extract.metadata_date, "docx-created", "weak"))
    written = content_date(extract.text)
    if written:
        found.append(DateEvidence(written, "content", "weak"))
    return found


def classify(name: str, extract: Extract) -> tuple[str | None, str]:
    """Guess the kind of record from its name and shape. None means: say --kind."""
    lower = name.lower()
    head = _without_headers(extract.text[:800]).lower()
    if "chat" in lower:
        return "chat", "file name says chat"
    if any(w in lower for w in ("summary", "recap", "assets for")):
        return "summary", "file name says summary"
    if any(cue in head for cue in ("meeting assets for", "quick recap", "meeting summary", "ai summary", "meeting recap")):
        return "summary", "opens like a generated summary"
    if any(w in lower for w in ("notes", "minutes", "agenda")):
        return "notes", "file name says notes"
    if extract.format in ("vtt", "srt"):
        return "transcript", "subtitle cues"
    if len(speakers(extract.text)) >= 2 or "transcript" in lower:
        return "transcript", "speaker turns"
    return None, "no name or shape cue; pass --kind"


# --------------------------------------------------------------------------
# the Zoom source
# --------------------------------------------------------------------------


@dataclass
class Meeting:
    date: Date
    start: str  # HH:MM:SS
    topic: str
    folder: Path
    transcript: Path | None = None
    other_files: list[Path] = field(default_factory=list)

    @property
    def slug(self) -> str:
        return slugify(self.topic)

    def to_dict(self) -> dict:
        return {
            "date": self.date.isoformat(),
            "start": self.start,
            "topic": self.topic,
            "slug": self.slug,
            "folder": str(self.folder),
            "transcript": str(self.transcript) if self.transcript else None,
            "other_files": [str(p) for p in self.other_files],
        }


@dataclass(frozen=True)
class SummaryResolution:
    text: str | None
    origin: str
    action: str
    mismatch_reason: str | None = None


def find_transcript(folder: Path) -> Path | None:
    """Prefer an explicit transcript file, then a VTT, then the largest text file."""
    candidates = [p for p in folder.iterdir() if p.is_file()]
    named = [p for p in candidates if "transcript" in p.name.lower()]
    for group in (
        [p for p in named if p.suffix.lower() == ".txt"],
        [p for p in named if p.suffix.lower() == ".vtt"],
        [p for p in candidates if p.suffix.lower() == ".vtt"],
        [p for p in candidates if p.suffix.lower() == ".txt"],
    ):
        if group:
            return max(group, key=lambda p: p.stat().st_size)
    return None


def scan_meetings(root: Path) -> list[Meeting]:
    if not root.is_dir():
        raise SystemExit(
            f"Zoom recordings directory not found: {root}\n"
            "Set ZOOM_RECORDINGS_DIR in the environment or the project .env, "
            "or name the files to stage (--transcript, --notes, ...)."
        )
    meetings: list[Meeting] = []
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        match = FOLDER_RE.match(folder.name)
        if not match:
            continue
        day, hh, mm, ss, topic = match.groups()
        transcript = find_transcript(folder)
        meetings.append(
            Meeting(
                date=Date.fromisoformat(day),
                start=f"{hh}:{mm}:{ss}",
                topic=topic.strip(),
                folder=folder,
                transcript=transcript,
                other_files=[
                    p for p in sorted(folder.iterdir()) if p.is_file() and p != transcript
                ],
            )
        )
    return meetings


def select_meetings(
    meetings: list[Meeting],
    *,
    on: Date | None,
    topic: str | None,
    latest: bool,
) -> list[Meeting]:
    picked = meetings
    if on:
        picked = [m for m in picked if m.date == on]
    if topic:
        needle = topic.lower()
        picked = [m for m in picked if needle in m.topic.lower()]
    picked.sort(key=lambda m: (m.date, m.start))
    if latest and picked:
        picked = [picked[-1]]
    return picked


# --------------------------------------------------------------------------
# Apple Mail
# --------------------------------------------------------------------------

MSG_SEP = "---ZMI-MSG---"
FIELD_SEP = "---ZMI-FLD---"
SUBJECT_RE = re.compile(
    re.escape(SUMMARY_SUBJECT_PREFIX) + r"\s+(.+?)\s+are ready", re.IGNORECASE
)

# Match on a real date window rather than a calendar day, so a late meeting whose
# summary email lands after midnight is still found. The window runs from the
# meeting's start time minus a grace margin through the given length. Setting
# `day` to 1 before `year`/`month` avoids the classic end-of-month overflow.
#
# This returns every message whose subject contains the needle in the window
# rather than filtering on the exact topic, because Zoom sanitises folder names
# (`<>` becomes `__`, `:` becomes `_`) while the email subject keeps the original
# punctuation. The caller matches the topics after normalising both.
APPLESCRIPT = r'''
on run argv
  set targetYear to (item 1 of argv) as integer
  set targetMonth to (item 2 of argv) as integer
  set targetDay to (item 3 of argv) as integer
  set earliest to (item 4 of argv) as integer
  set needle to (item 5 of argv)
  set msgSep to (item 6 of argv)
  set fldSep to (item 7 of argv)
  set windowLength to (item 8 of argv) as integer

  set windowStart to (current date)
  set day of windowStart to 1
  set year of windowStart to targetYear
  set month of windowStart to targetMonth
  set day of windowStart to targetDay
  set time of windowStart to 0
  set windowStart to windowStart + earliest
  set windowEnd to windowStart + windowLength

  set out to ""
  tell application "Mail"
    repeat with acct in accounts
      try
        repeat with mb in mailboxes of acct
          try
            set msgs to (every message of mb whose subject contains needle)
            repeat with m in msgs
              set dr to date received of m
              if dr >= windowStart and dr < windowEnd then
                set out to out & msgSep & linefeed & (subject of m) & linefeed & (sender of m) & linefeed & (dr as string) & linefeed & fldSep & linefeed & (content of m) & linefeed
              end if
            end repeat
          end try
        end repeat
      end try
    end repeat
  end tell
  return out
end run
'''


@dataclass(frozen=True)
class MailMessage:
    subject: str
    sender: str
    received: str
    content: str


def mail_messages(
    on: Date, *, needle: str, earliest_seconds: int, window_seconds: int
) -> list[MailMessage] | None:
    """Every message whose subject contains `needle`, received in the window. None on failure."""
    try:
        result = subprocess.run(
            [
                "osascript",
                "-",
                str(on.year),
                str(on.month),
                str(on.day),
                str(earliest_seconds),
                needle,
                MSG_SEP,
                FIELD_SEP,
                str(window_seconds),
            ],
            input=APPLESCRIPT,
            capture_output=True,
            text=True,
            timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"  mail lookup failed ({exc}); falling back to disk", file=sys.stderr)
        return None
    if result.returncode != 0:
        detail = result.stderr.strip().splitlines()[:1]
        print(f"  mail lookup failed ({detail}); falling back to disk", file=sys.stderr)
        return None
    messages = []
    for chunk in result.stdout.split(MSG_SEP):
        if FIELD_SEP not in chunk:
            continue
        head, _, content = chunk.partition(FIELD_SEP)
        fields = head.strip("\n").split("\n")
        subject = fields[0].strip() if fields else ""
        sender = fields[1].strip() if len(fields) > 1 else ""
        received = fields[2].strip() if len(fields) > 2 else ""
        messages.append(MailMessage(subject, sender, received, content.strip()))
    return messages


def strip_footer(text: str) -> str:
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if any(marker in line for marker in FOOTER_MARKERS):
            return "\n".join(lines[:i]).rstrip() + "\n"
    return text


def fetch_summary_from_mail(
    meeting: Meeting, *, grace_minutes: int = 10
) -> tuple[str | None, str | None]:
    """Ask Apple Mail for the Zoom summary email sent after this meeting ended."""
    hh, mm, ss = (int(x) for x in meeting.start.split(":"))
    earliest = max(0, hh * 3600 + mm * 60 + ss - grace_minutes * 60)
    messages = mail_messages(
        meeting.date, needle=SUMMARY_SUBJECT_PREFIX, earliest_seconds=earliest, window_seconds=24 * 60 * 60
    )
    if messages is None:
        return None, None

    matches = []
    mismatch_reason = None
    for message in messages:
        found = SUBJECT_RE.search(message.subject)
        if not found:
            continue
        if slugify(found.group(1)) != meeting.slug:
            reason = (
                f"Mail summary topic {found.group(1)!r} does not match selected "
                f"meeting topic {meeting.topic!r}"
            )
            print(f"  quarantining Mail summary: {reason}", file=sys.stderr)
            mismatch_reason = mismatch_reason or reason
            continue
        forwarded = not message.subject.strip().lower().startswith(SUMMARY_SUBJECT_PREFIX.lower())
        matches.append((forwarded, message.subject, message.content))
    if not matches:
        return None, mismatch_reason

    # Prefer the original over a forward of it.
    matches.sort(key=lambda m: m[0])
    _, subject, content = matches[0]
    return f"Subject: {subject}\n\n{strip_footer(content).strip()}\n", None


def email_date(text: str) -> Date | None:
    """Read the Date: header of an exported message. RFC 2822 or Mail's display form."""
    header = None
    for line in text.splitlines()[:30]:
        if line.lower().startswith("date:"):
            header = line.split(":", 1)[1].strip()
            break
    if not header:
        return None
    try:
        from email.utils import parsedate_to_datetime

        return parsedate_to_datetime(header).date()
    except (TypeError, ValueError, IndexError):
        pass
    # Apple Mail renders "8 July 2026 at 15:55:22 CEST".
    match = re.match(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", header)
    if match and match.group(2).lower() in MONTHS:
        day, month_name, year = match.groups()
        return Date(int(year), MONTHS[month_name.lower()], int(day))
    return None


def read_export(path: Path) -> str | None:
    if path.suffix.lower() == ".rtf":
        converted = subprocess.run(
            ["textutil", "-convert", "txt", "-stdout", str(path)],
            capture_output=True,
            text=True,
        )
        return converted.stdout if converted.returncode == 0 else None
    return path.read_text(errors="replace")


def fetch_summary_from_disk(meeting: Meeting) -> tuple[str | None, str | None]:
    """Fall back to a manually exported summary in the download inbox.

    Zoom names every export for a given topic identically, so the filename alone
    cannot tell one meeting from another. The export's own Date: header must
    match the meeting date, otherwise a stale file would be attached to the
    wrong meeting and become permanent project memory.
    """
    inbox = summary_inbox()
    if not inbox.is_dir():
        return None, None
    mismatch_reason = None
    for path in sorted(inbox.iterdir()):
        if path.suffix.lower() not in {".rtf", ".eml", ".txt"}:
            continue
        found = SUBJECT_RE.search(path.stem)
        if not found:
            continue
        text = read_export(path)
        if text is None:
            continue
        stamp = email_date(text)
        summary_topic = slugify(found.group(1))
        topic_matches = summary_topic == meeting.slug
        date_matches = stamp == meeting.date
        if not topic_matches or not date_matches:
            details = []
            if not topic_matches:
                details.append(
                    f"topic {found.group(1)!r} does not match selected meeting "
                    f"topic {meeting.topic!r}"
                )
            if not date_matches:
                where = stamp.isoformat() if stamp else "no parsable Date: header"
                details.append(f"dated {where}, selected meeting is {meeting.date}")
            reason = f"{path.name}: " + "; ".join(details)
            print(f"  quarantining {reason}", file=sys.stderr)
            mismatch_reason = mismatch_reason or reason
            continue
        return f"Source file: {path}\n\n{strip_footer(text).strip()}\n", None
    return None, mismatch_reason


def fetch_summary(meeting: Meeting, *, use_mail: bool = True) -> SummaryResolution:
    mail_reason = None
    if use_mail:
        text, mail_reason = fetch_summary_from_mail(meeting)
        if text:
            return SummaryResolution(text, "apple-mail", "stage")
    text, disk_reason = fetch_summary_from_disk(meeting)
    if text:
        return SummaryResolution(text, "download-inbox", "stage")
    if disk_reason:
        return SummaryResolution(None, "download-inbox", "quarantine", disk_reason)
    if mail_reason:
        return SummaryResolution(None, "apple-mail", "quarantine", mail_reason)
    return SummaryResolution(None, "not-found", "not_found")


# --------------------------------------------------------------------------
# staging
# --------------------------------------------------------------------------


def stage_paths(meeting: Meeting, dest: Path) -> tuple[Path, Path]:
    """Plain date names when the day is unambiguous, topic-suffixed otherwise.

    A plain name that already holds *this* meeting's transcript is reused, so
    re-running `stage` is idempotent instead of forking a second copy under the
    topic-suffixed name. The suffix is only for a genuinely different meeting on
    the same day.
    """
    day = meeting.date.isoformat()
    plain = dest / f"{day}.txt"
    plain_summary = dest / f"{day}-zoom-summary.txt"
    suffixed = dest / f"{day}-{meeting.slug}.txt"
    suffixed_summary = dest / f"{day}-{meeting.slug}-zoom-summary.txt"

    if suffixed.exists():
        return suffixed, suffixed_summary
    if not plain.exists():
        return (plain, plain_summary) if not plain_summary.exists() else (suffixed, suffixed_summary)
    if meeting.transcript and filecmp.cmp(meeting.transcript, plain, shallow=False):
        return plain, plain_summary
    return suffixed, suffixed_summary


@dataclass
class Item:
    """One file to write into the raw store: what it is, where from, its bytes."""

    kind: str  # transcript | summary | notes | chat | other | transcript_original
    dest: Path
    data: bytes
    origin: str  # zoom-folder | file:<name> | apple-mail | stdin | derived-from:<name>
    source: Path | None = None  # the original file, when there is one


@dataclass
class Plan:
    """Everything `stage` intends to do, decided before anything is written."""

    stem: str
    dest: Path
    items: list[Item] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)  # guards that refused
    notes: list[str] = field(default_factory=list)  # things the reader should know
    identity: list[dict] = field(default_factory=list)  # per-file date checks

    def refuse(self, why: str) -> None:
        self.refused.append(why)
        print(why, file=sys.stderr)


def same_bytes(path: Path, data: bytes) -> bool:
    return path.exists() and path.read_bytes() == data


def place(plan: Plan, item: Item, *, alternative: Path | None = None) -> None:
    """Add an item, reusing an identical file, or moving to `alternative` on a clash."""
    if same_bytes(item.dest, item.data) or not item.dest.exists():
        plan.items.append(item)
        return
    if alternative is not None and (same_bytes(alternative, item.data) or not alternative.exists()):
        plan.notes.append(f"{item.dest.name} holds different bytes; using {alternative.name}")
        item.dest = alternative
        plan.items.append(item)
        return
    hint = "; pass --topic to file a second meeting that day" if item.kind.startswith("transcript") else ""
    plan.refuse(
        f"{item.kind} guard: {item.dest} exists with different bytes; refusing to overwrite{hint}"
    )


def check_identity(plan: Plan, label: str, path: Path | None, extract: Extract, declared: Date) -> None:
    """Refuse when a date a person wrote into the file name contradicts the meeting date.

    Weak evidence (an email's send date, a document's created date, a date in
    the opening lines) is recorded beside the declared date and never blocks:
    a transcript is often emailed the next day, and a notes file may be older
    than the meeting it was extended for.
    """
    record: dict = {"file": label, "declared": declared.isoformat(), "evidence": []}
    for ev in date_evidence(path, extract):
        record["evidence"].append({"date": ev.date.isoformat(), "origin": ev.origin, "strength": ev.strength})
        if ev.strength == "strong" and ev.date != declared:
            plan.refuse(
                f"identity guard: {label} is named for {ev.date} but the meeting is {declared}; "
                "fix --date or rename the file"
            )
        elif ev.date != declared:
            plan.notes.append(
                f"{label}: {ev.origin} says {ev.date}, meeting is {declared} (recorded, not a guard)"
            )
    plan.identity.append(record)


def summary_origin(extract: Extract, name: str, declared: str | None) -> str:
    if declared:
        return slugify(declared)
    hints = vendor_hints(extract.text, name)
    return hints[0] if hints else "summary"


def named_dest(dest: Path, stem: str, kind: str, suffix: str, *, origin: str = "", srcslug: str = "") -> tuple[Path, Path | None]:
    """Primary and alternative destination for a kind of record under a stem.

    A transcript has no alternative: it is the meeting's identity, and a second
    one on the same day is filed under a topic the person names (--topic), not
    under whatever the download happened to be called.
    """
    if kind == "transcript":
        return dest / f"{stem}{suffix}", None
    if kind == "summary":
        tag = f"-{origin}-summary" if origin and origin != "summary" else "-summary"
        return dest / f"{stem}{tag}{suffix}", dest / f"{stem}{tag}-{srcslug}{suffix}"
    if kind in ("notes", "chat"):
        return dest / f"{stem}-{kind}{suffix}", dest / f"{stem}-{kind}-{srcslug}{suffix}"
    return dest / f"{stem}-{srcslug}{suffix}", dest / f"{stem}-{srcslug}-2{suffix}"


def add_file(
    plan: Plan,
    kind: str,
    path: Path,
    *,
    declared: Date,
    origin_flag: str | None,
) -> None:
    """Queue one named file.

    The original bytes are always preserved. When the file is not plain text,
    a derived `.txt` is written beside it and carries the kind; the original is
    recorded as `<kind>_original` so the memo can cite both.
    """
    try:
        extract = extract_file(path)
    except (ValueError, OSError) as exc:
        plan.refuse(f"{kind} guard: cannot read {path}: {exc}")
        return
    check_identity(plan, path.name, path, extract, declared)
    srcslug = slugify(re.sub(r"\d{4}-?\d{2}-?\d{2}", "", path.stem)) or "file"
    suffix = path.suffix.lower() or ".txt"
    origin = summary_origin(extract, path.name, origin_flag) if kind == "summary" else ""
    primary, alternative = named_dest(plan.dest, plan.stem, kind, suffix, origin=origin, srcslug=srcslug)
    original = Item(
        f"{kind}_original" if extract.derived else kind,
        primary,
        path.read_bytes(),
        f"file:{path.name}",
        source=path,
    )
    place(plan, original, alternative=alternative)
    if original not in plan.items:
        return
    if extract.derived:
        derived = Item(kind, original.dest.with_suffix(".txt"), extract.text.encode("utf-8"), f"derived-from:{original.dest.name}")
        place(plan, derived)
    for name, payload in extract.attachments:
        att_path = plan.dest / f"{plan.stem}-{slugify(Path(name).stem)}{Path(name).suffix.lower()}"
        place(plan, Item("other", att_path, payload, f"attachment:{name} of {path.name}"))
        plan.notes.append(f"{path.name} carried attachment {name}; staged as {att_path.name} (not converted)")


def add_text(plan: Plan, kind: str, text: str, *, origin: str, origin_flag: str | None = None, srcslug: str = "text") -> None:
    extract = Extract(text=text, format="plain", derived=False)
    tag = summary_origin(extract, "", origin_flag) if kind == "summary" else ""
    primary, alternative = named_dest(plan.dest, plan.stem, kind, ".txt", origin=tag, srcslug=srcslug)
    place(plan, Item(kind, primary, text.encode("utf-8"), origin), alternative=alternative)


def choose_stem(dest: Path, on: Date, topic: str | None, transcript_bytes: bytes | None, *, has_transcript: bool) -> str:
    """The plain date unless a different meeting already holds it, then date-topic."""
    day = on.isoformat()
    slug = slugify(topic) if topic else None
    if slug and (dest / f"{day}-{slug}.txt").exists():
        return f"{day}-{slug}"
    plain = dest / f"{day}.txt"
    if not plain.exists():
        return day
    if transcript_bytes is not None and plain.read_bytes() == transcript_bytes:
        return day
    if not has_transcript:
        return day  # notes, a summary or a chat for the meeting already staged that day
    # A different transcript holds the plain name. Without a topic the
    # transcript guard reports the clash rather than guessing a suffix.
    return f"{day}-{slug}" if slug else day


def execute(plan: Plan, *, quiet: bool) -> dict:
    """Write every queued item. Nothing is written when any guard refused."""
    staged: dict = {"transcript": None, "zoom_summary": None}
    stream = sys.stderr if quiet else sys.stdout
    if plan.refused:
        return staged
    plan.dest.mkdir(parents=True, exist_ok=True)
    for item in plan.items:
        existed = item.dest.exists()
        if not existed:
            if item.source is not None:
                shutil.copy2(item.source, item.dest)
                item.dest.chmod(0o644)
            else:
                item.dest.write_bytes(item.data)
        label = item.kind.replace("_", " ")
        # A transcript is the selected source; a summary is a verified one, because
        # identity is what admitted it.
        adjective = "verified" if "summary" in item.kind else "selected"
        state = f"already contains the {adjective} source" if existed else f"(via {item.origin})"
        print(f"{label}: {item.dest} {state}", file=stream)
        key = item.kind
        if key in staged and staged[key] is not None:
            staged.setdefault("more", []).append({"kind": key, "path": str(item.dest)})
        else:
            staged[key] = str(item.dest)
    return staged


def generic_sources_given(args: argparse.Namespace) -> bool:
    return bool(args.transcript or args.summary or args.notes or args.chat or args.file or args.mail_subject)


def cmd_stage(args: argparse.Namespace) -> int:
    dest = Path(args.dest).expanduser() if args.dest else raw_dir()
    quiet = bool(args.json)
    on = Date.fromisoformat(args.date) if args.date else None

    # ---- Zoom recording as the primary source ----
    meeting: Meeting | None = None
    summary: SummaryResolution | None = None
    zoom_mode = not generic_sources_given(args) or args.source == "zoom"
    if zoom_mode:
        meetings = select_meetings(scan_meetings(zoom_root()), on=on, topic=args.topic, latest=args.latest)
        if not meetings:
            print("No matching Zoom meeting found.", file=sys.stderr)
            return 1
        if len(meetings) > 1:
            print("Ambiguous selection; narrow it with --topic or --latest:", file=sys.stderr)
            for m in meetings:
                print(f"  {m.date} {m.start}  {m.topic}", file=sys.stderr)
            return 1
        meeting = meetings[0]
        on = meeting.date
        transcript_dest, summary_dest = stage_paths(meeting, dest)
        plan = Plan(stem=transcript_dest.stem, dest=dest)
        summary = fetch_summary(meeting, use_mail=not args.no_mail)
        if not meeting.transcript:
            plan.refuse(f"No transcript file in {meeting.folder}")
        else:
            data = meeting.transcript.read_bytes()
            if transcript_dest.exists() and not same_bytes(transcript_dest, data):
                plan.refuse(
                    f"transcript guard: {transcript_dest} exists with different bytes; "
                    "refusing to overwrite"
                )
            else:
                plan.items.append(Item("transcript", transcript_dest, data, "zoom-folder", source=meeting.transcript))
        if summary.text is not None:
            data = summary.text.encode()
            if summary_dest.exists() and not same_bytes(summary_dest, data):
                plan.refuse(
                    f"summary guard: {summary_dest} exists with different bytes; "
                    "refusing to overwrite"
                )
            else:
                plan.items.append(Item("zoom_summary", summary_dest, data, summary.origin))
    else:
        if on is None:
            # A date written into the transcript's own name is the one strong inference.
            candidates = [Path(p).expanduser() for p in (args.transcript or []) if p != "-"]
            for path in candidates:
                named = filename_date(path.name)
                if named:
                    on = named
                    print(f"date: {on} (from the file name {path.name}; pass --date to override)", file=sys.stderr)
                    break
        if on is None:
            print(
                "No meeting date. Pass --date YYYY-MM-DD; a date in an email header or document "
                "metadata is a hint, not an identity (see `inspect`).",
                file=sys.stderr,
            )
            return 1
        first_transcript = next((Path(p).expanduser() for p in (args.transcript or []) if p != "-"), None)
        transcript_bytes = None
        if first_transcript is not None and first_transcript.is_file():
            try:
                extract = extract_file(first_transcript)
                transcript_bytes = extract.text.encode("utf-8") if extract.derived else first_transcript.read_bytes()
            except (ValueError, OSError):
                transcript_bytes = None  # add_file reports the failure
        has_transcript = bool(args.transcript) or bool(args.mail_subject and args.kind in (None, "transcript"))
        plan = Plan(stem=choose_stem(dest, on, args.topic, transcript_bytes, has_transcript=has_transcript), dest=dest)

    assert on is not None

    # ---- named files, in any mode ----
    for kind, paths in (
        ("transcript", args.transcript or []),
        ("summary", args.summary or []),
        ("notes", args.notes or []),
        ("chat", args.chat or []),
    ):
        for raw in paths:
            if kind == "transcript" and meeting is not None:
                plan.refuse("transcript guard: the Zoom recording already supplies the transcript; drop --transcript or --source files")
                continue
            if raw == "-":
                text = sys.stdin.read()
                if not text.strip():
                    plan.refuse(f"{kind} guard: nothing arrived on stdin")
                    continue
                add_text(plan, kind, text, origin="stdin", origin_flag=args.origin)
                continue
            path = Path(raw).expanduser()
            if not path.is_file():
                plan.refuse(f"{kind} guard: {path} is not a file")
                continue
            add_file(plan, kind, path, declared=on, origin_flag=args.origin)
    for raw in args.file or []:
        path = Path(raw).expanduser()
        if not path.is_file():
            plan.refuse(f"file guard: {path} is not a file")
            continue
        try:
            extract = extract_file(path)
        except (ValueError, OSError) as exc:
            plan.refuse(f"file guard: cannot read {path}: {exc}")
            continue
        kind, why = (args.kind, "--kind") if args.kind else classify(path.name, extract)
        if kind is None:
            plan.refuse(f"file guard: {path.name}: {why}")
            continue
        if kind == "transcript" and (meeting is not None or args.transcript):
            plan.refuse(f"file guard: {path.name} looks like a transcript but one is already supplied; pass --kind")
            continue
        plan.notes.append(f"{path.name} classified as {kind} ({why})")
        add_file(plan, kind, path, declared=on, origin_flag=args.origin)

    # ---- a message from Apple Mail ----
    mail_record: dict | None = None
    if args.mail_subject:
        messages = mail_messages(on, needle=args.mail_subject, earliest_seconds=0, window_seconds=args.mail_days * 86400)
        if messages is None:
            plan.refuse("mail guard: Apple Mail lookup failed")
        else:
            if args.mail_from:
                messages = [m for m in messages if args.mail_from.lower() in m.sender.lower()]
            if not messages:
                plan.refuse(
                    f"mail guard: no message with subject containing {args.mail_subject!r} received "
                    f"from {on} over {args.mail_days} day(s)"
                )
            elif len(messages) > 1 and not args.mail_pick:
                plan.refuse("mail guard: several messages match; narrow --mail-subject/--mail-from or pass --mail-pick N:")
                for n, m in enumerate(messages, start=1):
                    print(f"  {n}. {m.received}  {m.sender}  {m.subject}", file=sys.stderr)
            else:
                message = messages[(args.mail_pick or 1) - 1]
                text = f"Subject: {message.subject}\nFrom: {message.sender}\nDate: {message.received}\n\n{message.content.strip()}\n"
                kind = args.kind or "transcript"
                if kind == "transcript" and (meeting is not None or args.transcript):
                    plan.refuse("mail guard: a transcript is already supplied; pass --kind for the message")
                else:
                    add_text(plan, kind, text, origin="apple-mail", origin_flag=args.origin, srcslug=slugify(message.subject))
                    mail_record = {"subject": message.subject, "from": message.sender, "received": message.received}

    if not plan.items and not plan.refused:
        plan.refuse("nothing to stage: name a Zoom meeting or at least one file")

    staged = execute(plan, quiet=quiet)

    if meeting is not None and summary is not None and not plan.refused:
        stream = sys.stderr if quiet else sys.stdout
        if summary.action == "not_found":
            print("zoom summary: not found; proceed from the transcript alone", file=stream)
        elif summary.action == "quarantine":
            print("zoom summary: quarantined; proceed from the transcript alone", file=stream)

    record = {
        **(meeting.to_dict() if meeting else {
            "date": on.isoformat(),
            "start": None,
            "topic": args.topic,
            "slug": slugify(args.topic) if args.topic else None,
            "folder": None,
            "transcript": None,
            "other_files": [],
        }),
        "source": "zoom" if meeting else "files",
        "stem": plan.stem,
        "staged": staged,
        "summary_origin": summary.origin if summary else None,
        "summary_action": summary.action if summary else None,
        "mismatch_reason": summary.mismatch_reason if summary else None,
        "refused": plan.refused,
        "notes": plan.notes,
        "identity": plan.identity,
    }
    if mail_record:
        record["mail"] = mail_record
    if args.json:
        print(json.dumps(record, indent=2))
    return 1 if plan.refused else 0


# --------------------------------------------------------------------------
# locate (Zoom) and inspect (any file)
# --------------------------------------------------------------------------


def cmd_locate(args: argparse.Namespace) -> int:
    meetings = select_meetings(
        scan_meetings(zoom_root()),
        on=Date.fromisoformat(args.date) if args.date else None,
        topic=args.topic,
        latest=args.latest,
    )
    if not meetings:
        print("No matching Zoom meeting found.", file=sys.stderr)
        return 1

    records = []
    for meeting in meetings:
        record = meeting.to_dict()
        if args.with_summary:
            summary = fetch_summary(meeting, use_mail=not args.no_mail)
            record["summary_origin"] = summary.origin
            record["summary_action"] = summary.action
            record["mismatch_reason"] = summary.mismatch_reason
            record["summary_chars"] = len(summary.text) if summary.text else 0
        records.append(record)

    if args.json:
        print(json.dumps(records, indent=2))
        return 0

    for record in records:
        print(f"{record['date']} {record['start']}  {record['topic']}")
        print(f"  folder:     {record['folder']}")
        print(f"  transcript: {record['transcript'] or 'NONE FOUND'}")
        if args.with_summary:
            print(
                f"  summary:    {record['summary_action']} via "
                f"{record['summary_origin']} ({record['summary_chars']} chars)"
            )
            if record["mismatch_reason"]:
                print(f"  mismatch:   {record['mismatch_reason']}")
    return 0


def inspect_file(path: Path) -> dict:
    record: dict = {"file": str(path)}
    try:
        extract = extract_file(path)
    except (ValueError, OSError) as exc:
        record["error"] = str(exc)
        return record
    kind, why = classify(path.name, extract)
    record.update(
        {
            "format": extract.format,
            "derived_text": extract.derived,
            "chars": len(extract.text),
            "lines": extract.text.count("\n"),
            "kind_guess": kind,
            "kind_reason": why,
            "speakers": speakers(extract.text),
            "timestamps": extract.timestamps,
            "first_timestamp": first_timestamp(extract.text),
            "vendor_hints": vendor_hints(extract.text, path.name),
            "dates": [
                {"date": ev.date.isoformat(), "origin": ev.origin, "strength": ev.strength}
                for ev in date_evidence(path, extract)
            ],
            "subject": extract.subject,
            "from": extract.sender,
            "attachments": [name for name, _ in extract.attachments],
            "opening": extract.text.strip()[:240],
        }
    )
    return record


def cmd_inspect(args: argparse.Namespace) -> int:
    records = [inspect_file(Path(p).expanduser()) for p in args.files]
    if args.json:
        print(json.dumps(records, indent=2))
        return 0 if all("error" not in r for r in records) else 1
    for r in records:
        print(r["file"])
        if "error" in r:
            print(f"  error:      {r['error']}")
            continue
        print(f"  format:     {r['format']}" + ("  (text is a conversion; original bytes are kept)" if r["derived_text"] else ""))
        print(f"  size:       {r['chars']} chars, {r['lines']} lines")
        print(f"  looks like: {r['kind_guess'] or 'unknown'} ({r['kind_reason']})")
        if r["speakers"]:
            print(f"  speakers:   {', '.join(r['speakers'])}")
        print(f"  timestamps: {r['timestamps']}" + (f", first {r['first_timestamp']}" if r["first_timestamp"] else ""))
        if r["vendor_hints"]:
            print(f"  tool hints: {', '.join(r['vendor_hints'])}")
        if r["subject"]:
            print(f"  subject:    {r['subject']}")
        if r["from"]:
            print(f"  from:       {r['from']}")
        if r["attachments"]:
            print(f"  attached:   {', '.join(r['attachments'])}")
        if r["dates"]:
            print("  dates:      " + "; ".join(f"{d['date']} ({d['origin']}, {d['strength']})" for d in r["dates"]))
        else:
            print("  dates:      none found; --date is required to stage")
        print(f"  opens:      {r['opening'][:120]!r}")
    return 0 if all("error" not in r for r in records) else 1


# --------------------------------------------------------------------------
# what the raw store holds
# --------------------------------------------------------------------------

def raw_kind(name: str) -> str:
    lower = name.lower()
    if "summary" in lower:
        return "summary"
    for word in ("notes", "chat"):
        if f"-{word}" in lower:
            return word
    if Path(lower).suffix in CONVERTIBLE_SUFFIXES:
        return "original"  # the bytes a derived .txt beside it was made from
    if Path(lower).suffix in PLAIN_SUFFIXES:
        return "transcript"
    return "other"


def cmd_list(args: argparse.Namespace) -> int:
    root = Path(args.dest).expanduser() if args.dest else raw_dir()
    memos = Path(args.memos).expanduser() if args.memos else memo_dir()
    if not root.is_dir():
        print(f"raw store not found: {root}", file=sys.stderr)
        return 1
    covered = set()
    for memo in memo_files(memos):
        day = memo_date(memo, parse_front_matter(memo.read_text(errors="replace")))
        if day != "unknown":
            covered.add(day)
    groups: dict[str, list[dict]] = {}
    for path in sorted(root.iterdir()):
        if not path.is_file() or path.name.startswith(".") or path.name.lower().startswith("readme"):
            continue
        named = filename_date(path.name)
        day = named.isoformat() if named else "undated"
        groups.setdefault(day, []).append(
            {"file": path.name, "kind": raw_kind(path.name), "bytes": path.stat().st_size}
        )
    rows = [
        {"date": day, "memo": day in covered, "files": files}
        for day, files in sorted(groups.items(), reverse=True)
    ]
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print(f"raw store: {display(root)}   memos: {display(memos)}")
    for row in rows:
        mark = "memo" if row["memo"] else "no memo"
        print(f"{row['date']}  [{mark}]")
        for f in row["files"]:
            print(f"    {f['kind']:10s} {f['file']}  ({f['bytes']} bytes)")
    undated = [r for r in rows if r["date"] == "undated"]
    if undated:
        print("\nundated files carry no date in their name; `inspect` them and stage with --date.")
    return 0


# --------------------------------------------------------------------------
# indexing curated memos
# --------------------------------------------------------------------------


def parse_front_matter(text: str) -> dict:
    """Tolerant reader for the small YAML subset the memo template uses."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    block = text[3:end].strip("\n")

    data: dict = {}
    current_key: str | None = None
    for raw in block.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indented = raw[0] in " \t"
        line = raw.strip()

        if indented and current_key:
            if line.startswith("- "):
                data.setdefault(current_key, [])
                if isinstance(data[current_key], list):
                    data[current_key].append(line[2:].strip())
            elif ":" in line:
                key, _, value = line.partition(":")
                if not isinstance(data.get(current_key), dict):
                    data[current_key] = {}
                data[current_key][key.strip()] = value.strip()
            continue

        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if not value:
            current_key = key
            data[key] = []
            continue
        current_key = key
        if value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            data[key] = [v.strip() for v in inner.split(",") if v.strip()] if inner else []
        else:
            data[key] = value.strip('"').strip("'")
    # A key declared with no children stays an empty list; drop those.
    return {k: v for k, v in data.items() if v not in ([], {})}


def memo_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    files = sorted(root.glob("meeting_summary_*.md"))
    nested = root / "meeting_summaries"
    if nested.is_dir():
        files += sorted(nested.glob("meeting_summary_*.md"))
    return files


def memo_date(path: Path, meta: dict) -> str:
    if isinstance(meta.get("date"), str):
        return meta["date"]
    match = MEMO_RE.match(path.name)
    if match:
        return "-".join(match.groups())
    return "unknown"


def memo_title(path: Path) -> str:
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


def cmd_index(args: argparse.Namespace) -> int:
    root = Path(args.memos).expanduser() if args.memos else memo_dir()
    out = Path(args.out).expanduser() if args.out else root / "meetings-index.md"

    indexed: list[tuple[str, str]] = []
    unindexed: list[tuple[str, str]] = []

    for path in memo_files(root):
        text = path.read_text(errors="replace")
        meta = parse_front_matter(text)
        rel = path.relative_to(root)
        day = memo_date(path, meta)
        if not meta:
            unindexed.append((day, f"| {day} | [`{rel}`]({rel}) | {memo_title(path)} |"))
            continue

        def cell(key: str, default: str = "") -> str:
            value = meta.get(key, default)
            if isinstance(value, list):
                return ", ".join(value) if value else default
            return str(value) if value else default

        counts = f"{len(meta.get('decisions', []))}D / {len(meta.get('actions', []))}A"
        tags = cell("tags")
        row = (
            f"| {day} | {cell('topic', '(untitled)')} | [`{rel}`]({rel}) | "
            f"{counts} | {cell('confidence', '?')} | {tags} |"
        )
        indexed.append((day, row))

    indexed.sort(key=lambda r: r[0], reverse=True)
    unindexed.sort(key=lambda r: r[0], reverse=True)

    lines = [
        "# Meetings index",
        "",
        "Generated by `scripts/meeting_intake.py index`. Do not edit by hand.",
        "",
        "Raw transcripts, summaries, notes and chat exports live in the configured",
        f"untracked raw store (`{display(raw_dir())}`). Each memo's front matter",
        "names its own sources.",
        "",
        f"Indexed memos: {len(indexed)}. Awaiting front matter: {len(unindexed)}.",
        "",
        "## Indexed",
        "",
        "| Date | Topic | Memo | Decisions / actions | Confidence | Tags |",
        "|---|---|---|---|---|---|",
        *[row for _, row in indexed],
    ]
    if unindexed:
        lines += [
            "",
            "## Awaiting front matter",
            "",
            "These predate the front-matter convention. Add front matter when one is",
            "next touched; do not backfill them all at once.",
            "",
            "| Date | Memo | Title |",
            "|---|---|---|",
            *[row for _, row in unindexed],
        ]
    lines.append("")

    out.write_text("\n".join(lines))
    print(f"wrote {out}  ({len(indexed)} indexed, {len(unindexed)} awaiting front matter)")
    return 0


# --------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_selectors(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--date", help="meeting date, YYYY-MM-DD (the identity of the meeting)")
        sub.add_argument("--topic", help="substring of the Zoom topic, or the topic for named files")
        sub.add_argument("--latest", action="store_true", help="keep only the most recent Zoom match")
        sub.add_argument("--no-mail", action="store_true", help="skip the Apple Mail lookup")

    p_locate = subparsers.add_parser("locate", help="(Zoom) find the meeting folder, transcript, summary")
    add_selectors(p_locate)
    p_locate.add_argument("--with-summary", action="store_true", help="also resolve the summary email")
    p_locate.add_argument("--json", action="store_true")
    p_locate.set_defaults(func=cmd_locate)

    p_inspect = subparsers.add_parser("inspect", help="say what one or more files are, without staging")
    p_inspect.add_argument("files", nargs="+")
    p_inspect.add_argument("--json", action="store_true")
    p_inspect.set_defaults(func=cmd_inspect)

    p_stage = subparsers.add_parser(
        "stage",
        help="copy meeting sources into the raw store",
        description=(
            "With only --date/--topic/--latest, stages a Zoom recording. Name files to stage "
            "them instead (or as well: --notes beside a Zoom transcript). Nothing is written "
            "when any guard refuses."
        ),
    )
    add_selectors(p_stage)
    p_stage.add_argument("--source", choices=["zoom", "files"], help="force the primary source")
    p_stage.add_argument("--transcript", action="append", metavar="FILE", help="a transcript file, or - for stdin")
    p_stage.add_argument("--summary", action="append", metavar="FILE", help="an auto-generated summary (Zoom, Teams, Otter, ...)")
    p_stage.add_argument("--notes", action="append", metavar="FILE", help="notes a person wrote")
    p_stage.add_argument("--chat", action="append", metavar="FILE", help="an in-meeting chat export")
    p_stage.add_argument("--file", action="append", metavar="FILE", help="a file to classify from its name and shape")
    p_stage.add_argument("--kind", choices=KINDS, help="the kind of every --file and --mail-subject record")
    p_stage.add_argument("--origin", help="which tool made a summary (zoom, teams, otter, ...); detected when omitted")
    p_stage.add_argument("--mail-subject", metavar="TEXT", help="stage the Apple Mail message whose subject contains TEXT")
    p_stage.add_argument("--mail-from", metavar="TEXT", help="narrow --mail-subject to a sender")
    p_stage.add_argument("--mail-days", type=int, default=3, help="days after --date to search Mail (default 3)")
    p_stage.add_argument("--mail-pick", type=int, metavar="N", help="which of several matching messages to take")
    p_stage.add_argument("--dest", help=f"destination directory (default: {raw_dir()})")
    p_stage.add_argument("--json", action="store_true")
    p_stage.set_defaults(func=cmd_stage)

    p_list = subparsers.add_parser("list", help="what the raw store holds, by date, and which dates have a memo")
    p_list.add_argument("--dest", help=f"raw store (default: {raw_dir()})")
    p_list.add_argument("--memos", help=f"memo directory (default: {memo_dir()})")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_index = subparsers.add_parser("index", help="rebuild the meetings index from memo front matter")
    p_index.add_argument("--memos", help=f"memo directory (default: {memo_dir()})")
    p_index.add_argument("--out", help="index path (default: <memos>/meetings-index.md)")
    p_index.set_defaults(func=cmd_index)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
