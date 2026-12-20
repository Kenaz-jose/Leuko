"""A YouTube video treated as a book.

The "pages" are transcript segments of about a minute. Each segment gets:
  - n            1, 2, 3 ... (plays the role of pdf_page)
  - label        "12:34" (plays the role of the printed page number)
  - start / end  seconds, so every citation can link to the exact moment

Captions come from the unofficial `youtube-transcript-api` package, which can break
when YouTube changes things. If it fails, the student uploads a .srt or .vtt file and
everything after this point works the same.
"""
from __future__ import annotations

import html
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

from app.core.errors import StudyAssistantError

SEGMENT_SECONDS = 60          # target length of one "page"
MAX_SEGMENT_WORDS = 400       # safety cap for fast speakers
FALLBACK_CHAPTER_SECONDS = 600
MIN_CHAPTERS = 3              # YouTube itself needs at least 3 chapters starting at 0:00
LANGUAGES = ["en", "en-US", "en-GB", "en-IN"]


class TranscriptError(StudyAssistantError):
    """Anything that stops us from getting a usable transcript. The message is shown to the student."""


# ---------------------------------------------------------------- data

@dataclass
class Cue:
    start: float
    end: float
    text: str


@dataclass
class Segment:
    n: int
    start: float
    end: float
    label: str
    text: str
    cues: list[Cue] = field(default_factory=list)     # the individual caption lines, for the player screen


@dataclass
class Chapter:
    title: str
    start: float
    first_segment: int
    last_segment: int
    source: str          # "youtube" or "auto"


@dataclass
class Transcript:
    video_id: str | None
    title: str
    url: str | None
    language: str
    generated: bool                      # True if these are YouTube's auto-captions
    source: str                          # "youtube-captions" or "subtitle-file"
    duration: float
    segments: list[Segment]
    chapters: list[Chapter] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Transcript":
        return Transcript(
            **{**d, "segments": [
                Segment(**{**s, "cues": [Cue(**c) for c in s.get("cues", [])]}) for s in d["segments"]
            ],
               "chapters": [Chapter(**c) for c in d.get("chapters", [])]}
        )


# ---------------------------------------------------------------- helpers

def fmt_ts(seconds: float) -> str:
    """75 -> '1:15', 3725 -> '1:02:05'."""
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def parse_ts(text: str) -> float | None:
    """'1:15' or '1:02:05' -> seconds."""
    parts = text.strip().split(":")
    if not 2 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        return None
    nums = [int(p) for p in parts]
    while len(nums) < 3:
        nums.insert(0, 0)
    return nums[0] * 3600 + nums[1] * 60 + nums[2]


def video_link(video_id: str, seconds: float) -> str:
    """Link that opens the video at an exact second."""
    return f"https://youtu.be/{video_id}?t={int(seconds)}"


_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_video_id(url: str) -> str:
    url = url.strip()
    if _ID.match(url):
        return url
    u = urlparse(url if "//" in url else "https://" + url)
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    vid = None
    if host == "youtu.be":
        vid = u.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        if u.path == "/watch":
            vid = parse_qs(u.query).get("v", [None])[0]
        else:
            m = re.match(r"^/(embed|shorts|live|v)/([^/?]+)", u.path)
            vid = m.group(2) if m else None
    if not vid or not _ID.match(vid):
        raise TranscriptError(
            "That does not look like a YouTube video link. "
            "Paste a link like https://www.youtube.com/watch?v=..."
        )
    return vid


_NOISE = re.compile(r"\[(?:music|applause|laughter|silence|inaudible)\]|♪+", re.IGNORECASE)


def clean_text(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", "", text))        # tags such as <c> and <00:01.000>
    text = _NOISE.sub(" ", text)
    text = re.sub(r"^\s*>>\s*", "", text)                      # speaker-change marker
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- subtitle files (.srt / .vtt)

_TIME = re.compile(
    r"(?P<a>(?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})\s*-->\s*(?P<b>(?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})"
)


def _to_seconds(stamp: str) -> float:
    stamp = stamp.replace(",", ".")
    parts = stamp.split(":")
    secs = float(parts.pop())
    mins = int(parts.pop()) if parts else 0
    hrs = int(parts.pop()) if parts else 0
    return hrs * 3600 + mins * 60 + secs


def parse_subtitles(raw: str) -> list[Cue]:
    """Parse .srt or .vtt text. Auto-caption .vtt files repeat lines while they scroll:
    repeated text is dropped."""
    raw = raw.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    cues: list[Cue] = []
    for block in re.split(r"\n\s*\n", raw):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            m = _TIME.search(line)
            if not m:
                continue
            text = clean_text(" ".join(lines[i + 1 :]))
            if text:
                cues.append(Cue(_to_seconds(m["a"]), _to_seconds(m["b"]), text))
            break
    if not cues:
        raise TranscriptError(
            "Could not read any captions from that file. Upload a .srt or .vtt subtitle file."
        )
    return _drop_rolling_repeats(cues)


def _drop_rolling_repeats(cues: list[Cue]) -> list[Cue]:
    out: list[Cue] = []
    for c in cues:
        if out:
            prev = out[-1].text
            if c.text == prev:
                out[-1].end = max(out[-1].end, c.end)
                continue
            if c.text.startswith(prev):                        # cue grew: keep only the longer one
                out[-1] = Cue(out[-1].start, c.end, c.text)
                continue
            if prev.endswith(c.text):
                continue
        out.append(c)
    return out


# ---------------------------------------------------------------- YouTube

def fetch_title(video_id: str) -> str:
    """Official oEmbed endpoint: stable, no key. Failure is not fatal."""
    try:
        r = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            timeout=10,
        )
        r.raise_for_status()
        return r.json().get("title") or video_id
    except Exception:
        return video_id


def fetch_description(video_id: str) -> str | None:
    """Best effort: the description holds the chapter list. Returns None if anything fails."""
    try:
        r = httpx.get(
            f"https://www.youtube.com/watch?v={video_id}",
            headers={"Accept-Language": "en"}, timeout=10, follow_redirects=True,
        )
        m = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', r.text)
        return json.loads(f'"{m.group(1)}"') if m else None
    except Exception:
        return None


def fetch_captions(video_id: str) -> tuple[list[Cue], str, bool]:
    """Returns (cues, language_code, is_auto_generated). Prefers human-made captions."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError as e:
        raise TranscriptError(
            "The caption library is missing. Run: pip install youtube-transcript-api"
        ) from e

    try:
        api = YouTubeTranscriptApi()
        listing = api.list(video_id)
        try:
            tr = listing.find_manually_created_transcript(LANGUAGES)
        except Exception:
            tr = listing.find_generated_transcript(LANGUAGES)
        fetched = tr.fetch()
        cues = [
            Cue(float(s.start), float(s.start) + float(s.duration), clean_text(s.text))
            for s in fetched
        ]
        language, generated = tr.language_code, bool(tr.is_generated)
    except TranscriptError:
        raise
    except Exception as e:
        raise _friendly_caption_error(e) from e

    cues = [c for c in cues if c.text]
    if not cues:
        raise TranscriptError(
            "The captions for this video are empty. Upload a .srt or .vtt subtitle file instead."
        )
    return cues, language, generated


def _friendly_caption_error(e: Exception) -> TranscriptError:
    name = type(e).__name__
    upload = " You can upload a .srt or .vtt subtitle file for this video instead."
    if name in ("TranscriptsDisabled", "NoTranscriptFound", "NoTranscriptAvailable"):
        return TranscriptError("This video has no English captions." + upload)
    if name in ("VideoUnavailable", "VideoUnplayable", "InvalidVideoId"):
        return TranscriptError("That video is unavailable (private, removed or region-locked).")
    if name in ("IpBlocked", "RequestBlocked"):
        return TranscriptError("YouTube is blocking caption requests from this network." + upload)
    if isinstance(e, (httpx.HTTPError, OSError)) or "connection" in str(e).lower():
        return TranscriptError("Could not reach YouTube. Check your internet connection.")
    return TranscriptError(
        f"Could not fetch captions ({name}). The caption library is unofficial and may "
        f"have broken after a YouTube change." + upload
    )


# ---------------------------------------------------------------- segments and chapters

def split_segments(cues: list[Cue], seconds: int = SEGMENT_SECONDS) -> list[Segment]:
    """Group caption cues into ~1 minute segments. A segment closes when the next cue starts
    at least `seconds` after the segment started (or the word cap is hit)."""
    cues = sorted(cues, key=lambda c: c.start)
    groups: list[list[Cue]] = []
    words = 0
    for c in cues:
        n_words = len(c.text.split())
        if groups and (c.start - groups[-1][0].start >= seconds or words + n_words > MAX_SEGMENT_WORDS):
            groups.append([])
            words = 0
        if not groups:
            groups.append([])
        groups[-1].append(c)
        words += n_words

    segments = []
    for i, g in enumerate(groups, 1):
        start = g[0].start
        segments.append(
            Segment(
                n=i,
                start=round(start, 2),
                end=round(max(c.end for c in g), 2),
                label=fmt_ts(start),
                text=re.sub(r"\s+", " ", " ".join(c.text for c in g)).strip(),
                cues=[Cue(round(c.start, 2), round(c.end, 2), c.text) for c in g],
            )
        )
    return segments


_CHAPTER_LINE = re.compile(r"^\W*((?:\d+:)?\d{1,2}:\d{2})\s*[-–—:.)]*\s*(.+?)\s*$")


def parse_chapters(description: str | None) -> list[tuple[float, str]]:
    """YouTube chapters are timestamp lines in the description. Valid only if the first is 0:00
    and there are at least 3 of them, as on YouTube."""
    if not description:
        return []
    found: list[tuple[float, str]] = []
    for line in description.splitlines():
        m = _CHAPTER_LINE.match(line)
        if m and (t := parse_ts(m.group(1))) is not None:
            if not found or t > found[-1][0]:
                found.append((t, m.group(2)))
    if len(found) < MIN_CHAPTERS or found[0][0] != 0:
        return []
    return found


def build_chapters(
    segments: list[Segment], youtube: list[tuple[float, str]] | None = None
) -> list[Chapter]:
    """YouTube chapters if the video has them, otherwise 10-minute chapters."""
    if not segments:
        return []
    if youtube:
        marks = [(t, title, "youtube") for t, title in youtube]
    else:
        total = segments[-1].end
        marks = [
            (float(t), f"Part {i + 1} ({fmt_ts(t)})", "auto")
            for i, t in enumerate(range(0, int(total) + 1, FALLBACK_CHAPTER_SECONDS))
        ]
    chapters: list[Chapter] = []
    for i, (t, title, src) in enumerate(marks):
        nxt = marks[i + 1][0] if i + 1 < len(marks) else float("inf")
        inside = [s.n for s in segments if t <= s.start < nxt or (i == 0 and s.start < nxt)]
        if inside:                                   # a chapter with no speech is skipped
            chapters.append(Chapter(title, t, min(inside), max(inside), src))
    return chapters


# ---------------------------------------------------------------- entry points

def build_transcript(
    cues: list[Cue], *, video_id: str | None, title: str, url: str | None,
    language: str, generated: bool, source: str,
    youtube_chapters: list[tuple[float, str]] | None = None,
) -> Transcript:
    segments = split_segments(cues)
    if not segments:
        raise TranscriptError("The transcript is empty.")
    return Transcript(
        video_id=video_id, title=title, url=url, language=language, generated=generated,
        source=source, duration=segments[-1].end, segments=segments,
        chapters=build_chapters(segments, youtube_chapters),
    )


def transcript_from_url(url: str) -> Transcript:
    vid = extract_video_id(url)
    cues, lang, generated = fetch_captions(vid)
    return build_transcript(
        cues, video_id=vid, title=fetch_title(vid), url=f"https://www.youtube.com/watch?v={vid}",
        language=lang, generated=generated, source="youtube-captions",
        youtube_chapters=parse_chapters(fetch_description(vid)),
    )


def transcript_from_subtitles(
    path: str | Path, url: str | None = None, title: str | None = None
) -> Transcript:
    """Subtitle file upload. If the student also gave the link, the video still plays and
    chapters/title are fetched; the file only replaces the captions."""
    path = Path(path)
    cues = parse_subtitles(path.read_text(encoding="utf-8", errors="replace"))
    vid = extract_video_id(url) if url else None
    return build_transcript(
        cues, video_id=vid, title=title or (fetch_title(vid) if vid else path.stem),
        url=f"https://www.youtube.com/watch?v={vid}" if vid else None,
        language="en", generated=False, source="subtitle-file",
        youtube_chapters=parse_chapters(fetch_description(vid)) if vid else None,
    )


def save_transcript(t: Transcript, index_dir: Path) -> Path:
    index_dir.mkdir(parents=True, exist_ok=True)
    out = index_dir / "transcript.json"
    out.write_text(json.dumps(t.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def load_transcript(index_dir: Path) -> Transcript:
    return Transcript.from_dict(json.loads((index_dir / "transcript.json").read_text(encoding="utf-8")))


if __name__ == "__main__":
    # python -m app.ingest.video <youtube-url> [--subs file.srt|file.vtt] [--out <index_dir>]
    args = sys.argv[1:]
    subs = args[args.index("--subs") + 1] if "--subs" in args else None
    out = args[args.index("--out") + 1] if "--out" in args else None
    link = next((a for a in args if not a.startswith("--") and a not in (subs, out)), None)

    try:
        t = transcript_from_subtitles(subs, link) if subs else transcript_from_url(link)
    except TranscriptError as e:
        sys.exit(f"error: {e}")

    kind = "auto-generated" if t.generated else "human/uploaded"
    print(f"{t.title!r}  {fmt_ts(t.duration)}  {len(t.segments)} segments  ({kind} captions, {t.source})")
    print("\nChapters:")
    for c in t.chapters:
        print(f"  {fmt_ts(c.start):>8}  {c.title}  [segments {c.first_segment}-{c.last_segment}, {c.source}]")
    print("\nFirst segments:")
    for s in t.segments[:5]:
        print(f"  [{s.label}] {s.text[:90]}...")
    if out:
        print(f"\nsaved {save_transcript(t, Path(out))}")
