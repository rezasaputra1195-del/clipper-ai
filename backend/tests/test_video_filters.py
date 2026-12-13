import unittest

from app import build_aspect_filter
from fastapi import HTTPException


class AspectFilterTests(unittest.TestCase):
    def test_crop_position_offsets(self):
        expected = {
            "atas": "(iw-ow)/2:0",
            "tengah": "(iw-ow)/2:(ih-oh)/2",
            "bawah": "(iw-ow)/2:ih-oh",
        }
        for position, offset in expected.items():
            with self.subTest(position=position):
                result = build_aspect_filter(1080, 1920, position)
                self.assertIn(f"crop=1080:1920:{offset}", result)
                self.assertTrue(result.endswith(",setsar=1"))

    def test_invalid_crop_position_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            build_aspect_filter(1080, 1920, "otomatis")
        self.assertEqual(error.exception.status_code, 422)

    def test_supported_output_dimensions_are_used(self):
        for width, height in ((1080, 1920), (1080, 1350), (1080, 1440), (1080, 1080)):
            with self.subTest(width=width, height=height):
                result = build_aspect_filter(width, height, "tengah")
                self.assertIn(f"scale={width}:{height}:force_original_aspect_ratio=increase", result)


if __name__ == "__main__":
    unittest.main()
