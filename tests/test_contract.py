"""公共契约的离线冒烟检查。"""

import json
import unittest
from pathlib import Path

from core.schemas import Source, validate_plan
from core.workflow import PRESET_ID, load_workflow


class ContractTest(unittest.TestCase):
    def setUp(self) -> None:
        fixture = Path(__file__).with_name("fixtures") / "edit_plan.json"
        self.raw = fixture.read_text(encoding="utf-8")
        self.sources = [
            Source("video_01", Path("samples/basketball.mp4"), 11.09),
            Source("video_02", Path("samples/campus.mp4"), 5.6),
        ]

    def test_preset_loads(self) -> None:
        self.assertEqual(load_workflow(PRESET_ID).workflow_id, PRESET_ID)
        with self.assertRaises(ValueError):
            load_workflow("unknown")

    def test_plan_preserves_order_and_accepts_end_at_duration(self) -> None:
        plan = validate_plan(self.raw, self.sources, PRESET_ID)
        self.assertEqual([clip.source_id for clip in plan.clips], ["video_01", "video_02"])
        self.assertEqual(plan.clips[1].end, 5.6)

    def test_mock_job_result_includes_shared_plan(self) -> None:
        fixture = Path(__file__).with_name("fixtures") / "job_result.json"
        mock = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual(mock["status"], "success")
        self.assertEqual(mock["plan"], json.loads(self.raw))

    def test_invalid_boundaries_are_rejected(self) -> None:
        for end in (12.0, 3.5, True, "7.8", float("nan"), float("inf")):
            with self.subTest(end=end):
                payload = json.loads(self.raw)
                payload["clips"][0]["end"] = end
                with self.assertRaises(ValueError):
                    validate_plan(json.dumps(payload), self.sources, PRESET_ID)

    def test_unknown_source_and_empty_plan_are_rejected(self) -> None:
        payload = json.loads(self.raw)
        payload["clips"][0]["source_id"] = "unknown"
        with self.assertRaises(ValueError):
            validate_plan(json.dumps(payload), self.sources, PRESET_ID)
        payload["clips"] = []
        with self.assertRaises(ValueError):
            validate_plan(json.dumps(payload), self.sources, PRESET_ID)


if __name__ == "__main__":
    unittest.main()
