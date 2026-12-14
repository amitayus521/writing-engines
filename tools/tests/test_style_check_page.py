#!/usr/bin/env python3
"""Safety and product-contract checks for the public browser-based style check."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import build_site  # noqa: E402


class StyleCheckPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "tools/templates/diagnose.html").read_text(encoding="utf-8")
        cls.page = build_site.diagnose_page()

    def test_page_is_generated_with_expected_input_and_report_sections(self):
        for expected in ('<textarea id="draft"', 'id="analyze"', 'id="results"',
                         'id="sample"', 'CAIFENG', "小处起笔", "冷笔白描", "复制体检摘要", "提交自愿体验反馈"):
            with self.subTest(expected=expected):
                self.assertIn(expected, self.page)

    def test_tool_does_not_transmit_or_persist_user_text(self):
        forbidden = re.compile(r"\b(fetch|XMLHttpRequest|sendBeacon)\b|localStorage|sessionStorage")
        self.assertIsNone(forbidden.search(self.source))

    def test_text_length_is_bounded_and_privacy_disclosure_is_present(self):
        self.assertIn('maxlength="15000"', self.source)
        self.assertIn("不上传", self.source)
        self.assertIn("工具不会主动保存输入", self.source)
        self.assertIn("原文未包含", self.source)

    def test_feedback_form_validates_demand_without_requesting_source_text(self):
        form = (ROOT / ".github/ISSUE_TEMPLATE/product-feedback.yml").read_text(encoding="utf-8")
        for field in ("scenario", "usefulness", "next_value", "return_intent"):
            self.assertIn(f"id: {field}", form)
        self.assertIn("暂时都不需要付费产品", form)
        self.assertIn("不要粘贴你的原文", form)

    def test_no_quality_score_claim_and_limits_are_disclosed(self):
        self.assertIn("观察，不是判决", self.source)
        self.assertIn("无法判断反讽、留白", self.source)
        self.assertIn("不等于你不会", self.source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
