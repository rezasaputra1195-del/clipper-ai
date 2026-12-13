import asyncio
import io
import tempfile
import unittest
from pathlib import Path

from app import (
    ass_timestamp,
    build_content_pack,
    format_srt_time,
    parse_srt_cues,
    score_context_window,
    write_styled_ass,
    suggest_clips,
)
from fastapi import HTTPException


SAMPLE_SRT = """1
00:00:01,000 --> 00:00:03,000
Kenapa hal ini bisa terjadi?

2
00:00:03,500 --> 00:00:05,000
Karena saya pernah mengalami masalah ini.

3
00:00:08,000 --> 00:00:10,000
Akhirnya saya menemukan solusinya!
"""


class SubtitleParsingTests(unittest.TestCase):
    def test_parse_srt_with_windows_and_html_tags(self):
        source = """1
00:00:01,250 --> 00:00:02,500
<i>Halo</i>
semua

2
00:00:03,000 --> 00:00:04,000
Tes berikutnya
"""
        self.assertEqual(
            parse_srt_cues(source),
            [(1.25, 2.5, "Halo semua"), (3.0, 4.0, "Tes berikutnya")],
        )

    def test_invalid_and_empty_cues_are_ignored(self):
        source = """1
00:00:02,000 --> 00:00:01,000
Waktu terbalik

2
00:00:03,000 --> 00:00:04,000

3
00:99:03,000 --> 00:99:04,000
Menit tidak valid

4
00:00:60,000 --> 00:00:61,000
Detik tidak valid

5
baris tanpa waktu
"""
        self.assertEqual(parse_srt_cues(source), [])

    def test_valid_srt_cue_with_trailing_display_settings(self):
        source = """1
00:00:01,000 --> 00:00:02,000 align:start position:10%
Teks valid
"""
        self.assertEqual(parse_srt_cues(source), [(1.0, 2.0, "Teks valid")])

    def test_time_formatters_round_to_milliseconds_and_centiseconds(self):
        self.assertEqual(format_srt_time(61.234), "00:01:01,234")
        self.assertEqual(ass_timestamp(61.239), "0:01:01.24")


class SuggestionEndpointTests(unittest.TestCase):
    def test_suggestions_ignore_subtitles_after_video_duration(self):
        source = """1
00:00:01,000 --> 00:00:02,000
Kenapa hal penting ini bisa terjadi?

2
00:00:07,000 --> 00:00:08,000
Ternyata ini rahasia besar!
"""
        upload = __import__("starlette.datastructures", fromlist=["UploadFile"]).UploadFile(
            file=io.BytesIO(source.encode("utf-8")),
            filename="sample.srt",
        )
        result = asyncio.run(
            suggest_clips(
                subtitles=upload,
                video_duration=5.0,
                clip_duration=3.0,
                max_clips=2,
            )
        )
        self.assertGreaterEqual(result["count"], 1)
        self.assertTrue(all(item["start_seconds"] < 5.0 for item in result["suggestions"]))
        self.assertTrue(all("rahasia besar" not in item["preview"] for item in result["suggestions"]))


class ClipTextTests(unittest.TestCase):
    def test_content_pack_uses_transcript_and_limits_hashtags(self):
        result = build_content_pack(
            "Kenapa usaha ini gagal? Saya pernah mencoba cara lama. "
            "Akhirnya solusi berhasil dan hasilnya lebih baik."
        )
        self.assertIn("Kenapa", result["hook"])
        self.assertIn("usaha", result["caption"])
        self.assertLessEqual(len(result["hashtags"]), 5)
        self.assertEqual(result["source"], "transkrip_klip")

    def test_context_score_rewards_question_answer_and_continuity(self):
        cues = parse_srt_cues(SAMPLE_SRT)[:2]
        score, reasons = score_context_window(cues)
        self.assertGreater(score, 0)
        self.assertIn("pola tanya-jawab", reasons)
        self.assertIn("cerita atau pengalaman pribadi", reasons)

    def test_ass_export_keeps_only_subtitles_inside_clip(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "clip.ass"
            write_styled_ass(SAMPLE_SRT, target, 2.0, 5.0, 42, "bawah", "kuning")
            output = target.read_text(encoding="utf-8")
            self.assertIn("Dialogue: 0,0:00:00.00,0:00:01.00", output)
            self.assertIn("Dialogue: 0,0:00:01.50,0:00:03.00", output)
            self.assertEqual(output.count("Dialogue: "), 2)
            self.assertIn("&H0000FFFF", output)

    def test_ass_rejects_unknown_style(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "clip.ass"
            with self.assertRaises(HTTPException):
                write_styled_ass(SAMPLE_SRT, target, 0, 10, 42, "kiri", "putih")


if __name__ == "__main__":
    unittest.main()
