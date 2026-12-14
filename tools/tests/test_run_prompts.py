#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for prompt-manifest validation and missing-output handling."""

import io
import json
import tempfile
import unittest
from pathlib import Path

from tools import run_prompts


class TestManifestValidation(unittest.TestCase):
    def test_duplicate_prompt_ids_are_rejected(self):
        manifest = {"prompts": [
            {"id": "p1", "assertions": [{"type": "manual"}]},
            {"id": "p1", "assertions": [{"type": "manual"}]},
        ]}
        self.assertTrue(any("重复" in e for e in run_prompts.validate_manifest(manifest)))

    def test_invalid_regex_is_rejected_before_execution(self):
        manifest = {"prompts": [{
            "id": "p1", "assertions": [{"type": "any_regex", "value": "("}],
        }]}
        self.assertTrue(any("正则无效" in e for e in run_prompts.validate_manifest(manifest)))

    def test_unknown_assertion_is_rejected(self):
        manifest = {"prompts": [{
            "id": "p1", "assertions": [{"type": "looks_good"}],
        }]}
        self.assertTrue(any("不支持" in e for e in run_prompts.validate_manifest(manifest)))

    def test_legacy_list_manifest_is_supported(self):
        self.assertEqual(run_prompts.validate_manifest([
            {"id": "p1", "assertions": [{"type": "manual"}]},
        ]), [])

    def test_count_assertion_requires_an_explicit_limit(self):
        manifest = {"prompts": [{
            "id": "p1", "assertions": [{"type": "count_min", "pattern": "x+"}],
        }]}
        self.assertTrue(any("整数计数阈值" in e for e in run_prompts.validate_manifest(manifest)))

    def test_no_regex_with_capture_groups_formats_matches(self):
        assertion = {"type": "no_regex", "value": "(bad)(phrase)"}
        self.assertEqual(run_prompts.check(assertion, "badphrase", None), (False, "命中 badphrase"))


class TestRunnerFailureModes(unittest.TestCase):
    def test_missing_example_is_an_error_not_a_silent_skip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            engine = root / "sample-writing"
            engine.mkdir()
            (engine / "test-prompts.json").write_text(json.dumps({
                "prompts": [{"id": "p1", "assertions": [{"type": "manual"}]}],
            }), encoding="utf-8")
            output = io.StringIO()
            failures, errors = run_prompts.run_engine("sample-writing", root, output)
        self.assertEqual((failures, errors), (0, 1))
        self.assertIn("无产出文件", output.getvalue())

    def test_ambiguous_example_match_is_an_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            engine = root / "sample-writing"
            examples = engine / "examples"
            examples.mkdir(parents=True)
            (engine / "test-prompts.json").write_text(json.dumps({
                "prompts": [{"id": "p1", "assertions": [{"type": "manual"}]}],
            }), encoding="utf-8")
            (examples / "p1-first.md").write_text("one", encoding="utf-8")
            (examples / "p1-second.md").write_text("two", encoding="utf-8")
            output = io.StringIO()
            failures, errors = run_prompts.run_engine("sample-writing", root, output)
        self.assertEqual((failures, errors), (0, 1))
        self.assertIn("多个产出文件", output.getvalue())

    def test_empty_sample_fails_checker_assertion_without_crashing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            engine = root / "sample-writing"
            examples = engine / "examples"
            examples.mkdir(parents=True)
            (engine / "test-prompts.json").write_text(json.dumps({
                "prompts": [{"id": "p1", "assertions": [
                    {"type": "checker_max", "value": 30},
                ]}],
            }), encoding="utf-8")
            (examples / "p1-empty.md").write_text("  \n", encoding="utf-8")
            output = io.StringIO()
            failures, errors = run_prompts.run_engine("sample-writing", root, output)
        self.assertEqual((failures, errors), (1, 0))
        self.assertIn("空文本无法评分", output.getvalue())

    def test_all_repository_manifests_have_one_example_per_prompt(self):
        engine_dirs = sorted(run_prompts.ROOT.glob("*-writing"))
        self.assertGreater(len(engine_dirs), 0)
        for engine_dir in engine_dirs:
            manifest_path = engine_dir / "test-prompts.json"
            with self.subTest(engine=engine_dir.name):
                self.assertTrue(manifest_path.is_file())
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                self.assertEqual(run_prompts.validate_manifest(manifest), [])
                prompts = manifest if isinstance(manifest, list) else manifest["prompts"]
                for prompt in prompts:
                    matches = list((engine_dir / "examples").glob(f"{prompt['id']}*.md"))
                    self.assertEqual(len(matches), 1, f"{prompt['id']}: {matches}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
