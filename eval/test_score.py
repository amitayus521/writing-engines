#!/usr/bin/env python3
"""Input-contract tests for the blind-evaluation scorer."""

import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import score


class ScoreInputTests(unittest.TestCase):
    def valid_key(self):
        return {
            topic: dict(zip(score.LABELS, score.ENGINES))
            for topic in score.topic_ids()
        }

    def write_key(self, path, key):
        path.write_text(json.dumps(key), encoding="utf-8")

    def test_valid_key_loads(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "key.json"
            key = self.valid_key()
            self.write_key(path, key)
            self.assertEqual(score.load_key(path), key)

    def test_key_rejects_missing_or_extra_topics(self):
        expected = score.topic_ids()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "key.json"
            missing = self.valid_key()
            missing.pop(expected[0])
            self.write_key(path, missing)
            with self.assertRaises(SystemExit):
                score.load_key(path)

            extra = self.valid_key()
            extra["unknown"] = dict(zip(score.LABELS, score.ENGINES))
            self.write_key(path, extra)
            with self.assertRaises(SystemExit):
                score.load_key(path)

    def test_key_rejects_duplicate_engine_mapping(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "key.json"
            key = self.valid_key()
            key[score.topic_ids()[0]]["D"] = "baseline"
            self.write_key(path, key)
            with self.assertRaises(SystemExit):
                score.load_key(path)

    def test_duplicate_rater_topic_row_is_invalid(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rankings.csv"
            with path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["topic", "rater", "rank1", "rank2", "rank3", "rank4", "note"])
                row = ["t01", "R1", "A", "B", "C", "D", ""]
                writer.writerow(row)
                writer.writerow(row)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                rows, invalid = score.load_rankings(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(invalid, 1)
        self.assertIn("重复提交", stderr.getvalue())

    def test_malformed_row_is_counted_as_error(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rankings.csv"
            path.write_text(
                "topic,rater,rank1,rank2,rank3,rank4\n"
                "t01,R1,A,A,C,D\n",
                encoding="utf-8",
            )
            with contextlib.redirect_stderr(io.StringIO()):
                rows, invalid = score.load_rankings(path)
        self.assertEqual(rows, [])
        self.assertEqual(invalid, 1)

    def test_assignment_coverage_detects_missing_and_unassigned_rows(self):
        assignments = {"t01": ["R1", "R2"]}
        rows = [{"topic": "t01", "rater": "R1"}, {"topic": "t01", "rater": "R3"}]
        missing, unexpected = score.assignment_gaps(rows, assignments)
        self.assertEqual(missing, [("t01", "R2")])
        self.assertEqual(unexpected, [("t01", "R3")])

    def test_assign_file_rejects_duplicate_rater(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            topics = score.topic_ids()
            (root / "assign.json").write_text(json.dumps({
                topic: ["R1", "R1"] for topic in topics
            }), encoding="utf-8")
            with patch.object(score, "HERE", root), patch.object(score, "topic_ids", return_value=topics):
                with self.assertRaises(SystemExit):
                    score.load_assign()

    def test_scorer_selftest(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(score.selftest(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
