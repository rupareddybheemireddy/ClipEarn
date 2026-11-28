import tempfile
import unittest
from pathlib import Path

from app import (
    ClipEarnError,
    create_app,
    parse_clip_count,
    score_moment,
    select_moments,
    validate_options,
    validate_video_url,
)


class BackendUtilityTests(unittest.TestCase):
    def test_clip_count_accepts_only_supported_choices(self):
        for count in (1, 3, 5, 10):
            self.assertEqual(parse_clip_count(str(count)), count)
        with self.assertRaises(ClipEarnError):
            parse_clip_count(2)

    def test_options_validate_formats_and_language(self):
        options = validate_options(
            {
                "count": "5",
                "aspect_ratio": "4:5",
                "output_format": "mov",
                "style": "educational",
                "language": "telugu",
                "subtitles": "false",
            }
        )
        self.assertEqual(options["count"], 5)
        self.assertEqual(options["aspect_ratio"], "4:5")
        self.assertFalse(options["subtitles"])
        with self.assertRaises(ClipEarnError):
            validate_options({"output_format": "avi"})

    def test_url_validation_rejects_non_video_hosts(self):
        self.assertEqual(
            validate_video_url("https://www.youtube.com/watch?v=example"),
            "https://www.youtube.com/watch?v=example",
        )
        for url in ("file:///video.mp4", "http://127.0.0.1/video.mp4", "https://example.com/video"):
            with self.subTest(url=url), self.assertRaises(ClipEarnError):
                validate_video_url(url)

    def test_moment_selection_returns_ranked_non_overlapping_clips(self):
        segments = [
            {"start": 0, "end": 10, "text": "This is the best discovery!"},
            {"start": 10, "end": 20, "text": "It changes everything."},
            {"start": 20, "end": 30, "text": "Why does it work?"},
            {"start": 30, "end": 40, "text": "Here is the surprising answer."},
            {"start": 40, "end": 50, "text": "The answer is simple."},
            {"start": 50, "end": 60, "text": "This is another important idea!"},
            {"start": 60, "end": 70, "text": "It can help you today."},
        ]

        moments = select_moments(segments, 3)

        self.assertEqual(len(moments), 3)
        for previous, current in zip(moments, moments[1:]):
            self.assertLessEqual(previous["end"], current["start"])
        self.assertTrue(all(0 <= moment["score"] <= 100 for moment in moments))
        self.assertGreaterEqual(
            score_moment("An amazing discovery!", 5),
            score_moment("A plain sentence.", 5),
        )


class BackendRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app(Path(self.temp_dir.name))
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_health_endpoint_and_history(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "ok")
        self.assertEqual(self.client.get("/api/clips").json, {"clips": []})

    def test_upload_rejects_missing_or_unsupported_video(self):
        missing = self.client.post("/api/clip", data={})
        self.assertEqual(missing.status_code, 400)
        self.assertIn("error", missing.json)

        unsupported = self.client.post(
            "/api/clip",
            data={"video": (tempfile.SpooledTemporaryFile(), "recording.avi")},
            content_type="multipart/form-data",
        )
        self.assertEqual(unsupported.status_code, 400)
        self.assertIn("MP4, MOV, MKV or WEBM", unsupported.json["error"])


if __name__ == "__main__":
    unittest.main()
