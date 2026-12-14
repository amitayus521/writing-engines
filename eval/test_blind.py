#!/usr/bin/env python3
"""Regression tests for blind-package metadata validation and read-only checks."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import blind


class BlindMetadataTests(unittest.TestCase):
    def test_check_mode_can_build_missing_assignment_without_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            topics = ["t01", "t02"]
            with patch.object(blind, "HERE", root):
                result = blind.load_assign(topics, write_missing=False)
            self.assertEqual(result, blind.build_assign(topics))
            self.assertFalse((root / "assign.json").exists())

    def test_generation_mode_persists_assignment(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            topics = ["t01"]
            with patch.object(blind, "HERE", root):
                result = blind.load_assign(topics)
            self.assertEqual(json.loads((root / "assign.json").read_text(encoding="utf-8")), result)

    def test_duplicate_or_unknown_assigned_rater_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "assign.json").write_text(json.dumps({"t01": ["R1", "R1"]}), encoding="utf-8")
            with patch.object(blind, "HERE", root):
                with self.assertRaises(SystemExit):
                    blind.load_assign(["t01"], write_missing=False)

    def test_key_must_map_all_labels_to_distinct_engines(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bad_key = {"t01": {"A": "baseline", "B": "baseline", "C": "feature-writing", "D": "zhexuan-writing"}}
            (root / "key.json").write_text(json.dumps(bad_key), encoding="utf-8")
            with patch.object(blind, "HERE", root):
                with self.assertRaises(SystemExit):
                    blind.load_key(["t01"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
