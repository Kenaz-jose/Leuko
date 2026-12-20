import pytest

from app.ingest.video import (
    Cue, TranscriptError, build_chapters, build_transcript, extract_video_id, fmt_ts,
    parse_chapters, parse_subtitles, parse_ts, split_segments, video_link,
)
from app.ingest.video_pipeline import transcript_chunks

SRT = """1
00:00:00,000 --> 00:00:04,000
>> Welcome to the lecture on [Music] entropy.

2
00:00:04,000 --> 00:00:09,500
Entropy measures <i>disorder</i>.

3
00:01:05,250 --> 00:01:10,000
Now the second law.
"""

VTT = """WEBVTT

00:00:00.000 --> 00:00:02.000
heat flows from hot

00:00:02.000 --> 00:00:04.000
heat flows from hot
to cold bodies

00:00:04.000 --> 00:00:06.000
to cold bodies
"""

DESC = """Thermodynamics lecture
0:00 Introduction
2:30 - First law
1:02:10 Second law
see also 5:00 in the book
"""


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30s",
    "https://youtu.be/dQw4w9WgXcQ?si=abc",
    "youtube.com/embed/dQw4w9WgXcQ",
    "https://m.youtube.com/shorts/dQw4w9WgXcQ",
    "dQw4w9WgXcQ",
])
def test_video_id(url):
    assert extract_video_id(url) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", ["https://example.com/watch?v=dQw4w9WgXcQ", "hello", "https://youtu.be/x"])
def test_bad_links(url):
    with pytest.raises(TranscriptError):
        extract_video_id(url)


def test_timestamps():
    assert fmt_ts(75) == "1:15" and fmt_ts(3725) == "1:02:05"
    assert parse_ts("1:02:05") == 3725 and parse_ts("2:30") == 150 and parse_ts("abc") is None
    assert video_link("dQw4w9WgXcQ", 754.9) == "https://youtu.be/dQw4w9WgXcQ?t=754"


def test_srt_cleaning():
    cues = parse_subtitles(SRT)
    assert cues[0].text == "Welcome to the lecture on entropy."
    assert cues[1].text == "Entropy measures disorder."
    assert cues[2].start == 65.25


def test_vtt_rolling_repeats_collapse():
    cues = parse_subtitles(VTT)
    assert [c.text for c in cues] == ["heat flows from hot to cold bodies"]


def test_unreadable_file():
    with pytest.raises(TranscriptError):
        parse_subtitles("not a subtitle file")


def test_segments_about_a_minute():
    cues = [Cue(i * 5, i * 5 + 5, f"sentence number {i}.") for i in range(60)]   # 5 minutes
    segs = split_segments(cues)
    assert [s.label for s in segs] == ["0:00", "1:00", "2:00", "3:00", "4:00"]
    assert [s.n for s in segs] == [1, 2, 3, 4, 5]
    assert segs[0].end == 60


def test_word_cap_splits_fast_speech():
    cues = [Cue(i, i + 1, " ".join(["word"] * 100)) for i in range(10)]
    assert len(split_segments(cues)) >= 3


def test_youtube_chapters_need_zero_start_and_three_entries():
    assert parse_chapters(DESC) == [(0, "Introduction"), (150, "First law"), (3730, "Second law")]
    assert parse_chapters("2:00 a\n3:00 b\n4:00 c") == []        # does not start at 0:00
    assert parse_chapters("0:00 a\n1:00 b") == []                 # fewer than 3
    assert parse_chapters(None) == []


def test_chapters_map_to_segments():
    cues = [Cue(i * 30, i * 30 + 30, f"text {i}.") for i in range(20)]       # 10 minutes
    segs = split_segments(cues)
    yt = [(0, "Intro"), (180, "Middle"), (420, "End")]
    ch = build_chapters(segs, yt)
    assert [(c.title, c.first_segment, c.last_segment) for c in ch] == [
        ("Intro", 1, 3), ("Middle", 4, 7), ("End", 8, 10)]


def test_fallback_ten_minute_chapters():
    cues = [Cue(i * 30, i * 30 + 30, f"text {i}.") for i in range(50)]       # 25 minutes
    ch = build_chapters(split_segments(cues))
    assert [c.source for c in ch] == ["auto"] * 3
    assert ch[1].start == 600 and ch[1].first_segment == 11


def test_chunks_carry_timestamp_as_page_label():
    cues = [Cue(i * 30, i * 30 + 30, f"text {i}.") for i in range(6)]
    t = build_transcript(cues, video_id="dQw4w9WgXcQ", title="T", url=None,
                         language="en", generated=False, source="subtitle-file")
    chunks = transcript_chunks(t, "abcdef123456")
    assert [(c.pdf_page, c.printed_page) for c in chunks] == [(1, "0:00"), (2, "1:00"), (3, "2:00")]
    assert chunks[0].chunk_id == "abcdef12-p0001-00"
