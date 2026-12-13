import asyncio
import io
import json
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
    normalize_batch_segments,
)
from fastapi import HTTPException
from starlette.datastructures import UploadFile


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
00:01:07,000 --> 00:01:08,000
Ternyata ini rahasia besar!
"""
        upload = UploadFile(
            file=io.BytesIO(source.encode("utf-8")),
            filename="sample.srt",
        )
        result = asyncio.run(
            suggest_clips(
                subtitles=upload,
                video_duration=60.0,
                clip_duration=60.0,
                max_clips=2,
            )
        )
        self.assertGreaterEqual(result["count"], 1)
        self.assertTrue(all(item["start_seconds"] < 60.0 for item in result["suggestions"]))
        self.assertTrue(all("rahasia besar" not in item["preview"] for item in result["suggestions"]))

    def test_suggestions_reject_video_shorter_than_fifteen_seconds(self):
        upload = UploadFile(file=io.BytesIO(b"1\\n00:00:01,000 --> 00:00:02,000\\nTeks uji\\n"), filename="short.srt")
        with self.assertRaises(HTTPException) as error:
            asyncio.run(
                suggest_clips(
                    subtitles=upload,
                    video_duration=14.0,
                    clip_duration=60.0,
                    max_clips=2,
                )
            )
        self.assertEqual(error.exception.status_code, 422)



class BatchSegmentValidationTests(unittest.TestCase):
    def test_accepts_valid_numeric_segments(self):
        self.assertEqual(
            normalize_batch_segments('[{"start_seconds":0,"duration_seconds":60},{"start_seconds":45.5,"duration_seconds":120}]'),
            [(0.0, 60.0), (45.5, 120.0)],
        )

    def test_rejects_non_numeric_values_and_booleans(self):
        for payload in (
            '[{"start_seconds":"0","duration_seconds":30}]',
            '[{"start_seconds":true,"duration_seconds":30}]',
            '[{"start_seconds":0,"duration_seconds":false}]',
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(HTTPException):
                    normalize_batch_segments(payload)

    def test_rejects_non_finite_values(self):
        with self.assertRaises(HTTPException) as error:
            normalize_batch_segments('[{"start_seconds":NaN,"duration_seconds":60}]')
        self.assertEqual(error.exception.status_code, 422)

    def test_rejects_empty_or_too_many_segments(self):
        for payload in ("[]", json.dumps([{"start_seconds": 0, "duration_seconds": 60}] * 21)):
            with self.subTest(payload=payload):
                with self.assertRaises(HTTPException):
                    normalize_batch_segments(payload)

    def test_rejects_negative_start_and_invalid_duration(self):
        for start, duration in ((-1, 60), (0, 14), (0, 0), (0, 601)):
            payload = json.dumps([{"start_seconds": start, "duration_seconds": duration}])
            with self.subTest(start=start, duration=duration):
                with self.assertRaises(HTTPException):
                    normalize_batch_segments(payload)

    def test_accepts_minimum_fifteen_second_clip(self):
        self.assertEqual(
            normalize_batch_segments('[{"start_seconds":0,"duration_seconds":15}]'),
            [(0.0, 15.0)],
        )

    def test_rejects_clip_shorter_than_fifteen_seconds(self):
        with self.assertRaises(HTTPException) as error:
            normalize_batch_segments('[{"start_seconds":0,"duration_seconds":14.9}]')
        self.assertEqual(error.exception.status_code, 422)

    def test_accepts_maximum_ten_minute_clip(self):
        self.assertEqual(
            normalize_batch_segments('[{"start_seconds":0,"duration_seconds":600}]'),
            [(0.0, 600.0)],
        )

    def test_accepts_total_output_exactly_two_hours(self):
        payload = json.dumps([{"start_seconds": 0, "duration_seconds": 600}] * 12)
        self.assertEqual(len(normalize_batch_segments(payload)), 12)

    def test_rejects_total_output_over_two_hours(self):
        payload = json.dumps([{"start_seconds": 0, "duration_seconds": 600}] * 13)
        with self.assertRaises(HTTPException):
            normalize_batch_segments(payload)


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
