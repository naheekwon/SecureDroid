"""Dataset boundaries, logical CSV records, and bounded sample pagination."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
import unittest
from unittest.mock import patch

from flask import Flask

from graduation.web.sample_selection import available_samples, lookup_rules, sample_index, sample_page


class SampleSelectionTests(unittest.TestCase):
    def test_all_pages_cover_dataset_once_and_lookup_selects_exact_row(self):
        samples = range(36000)
        seen = []
        for page in range(1, 361):
            view = sample_page(samples, page=str(page))
            self.assertLessEqual(len(view["samples"]), 100)
            seen.extend(view["samples"])
        self.assertEqual(seen, list(samples))
        self.assertEqual(sample_page(samples)["selected"], 3)
        for index, page in ((0, 1), (99, 1), (100, 2), (35999, 360)):
            view = sample_page(samples, sample=str(index), page="1")
            self.assertEqual(view["selected"], index)
            self.assertEqual(view["page"], page)

    def test_invalid_indices_pages_and_empty_dataset(self):
        for value in (None, "", "-1", "36000", "1.5", "1.0", "1e2", "not-int", 1.5, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                sample_index(value, range(36000))
        for page in ("0", "-1", "361", "not-int"):
            with self.subTest(page=page), self.assertRaises(ValueError):
                sample_page(range(36000), page=page)
        view = sample_page(range(0))
        self.assertEqual(view["total"], 0)
        self.assertIsNone(view["selected"])
        with self.assertRaises(ValueError):
            sample_page(range(0), sample="0")

    def test_partial_page_and_sparse_allowlist(self):
        self.assertEqual(list(sample_page(range(203), page="3")["samples"]), [200, 201, 202])
        self.assertEqual(sample_page((0, 3, 199), sample="199")["page"], 1)
        with self.assertRaises(ValueError):
            sample_index("1", (0, 3, 199))

    def test_lookup_hints_and_validation_share_actual_ids(self):
        for samples in (range(36000), range(20, 23), (4, 8, 19), range(0)):
            with self.subTest(samples=samples):
                rules = sample_page(samples)["lookup"]
                self.assertEqual(rules, lookup_rules(samples))
                for value in ("", "3.5", "3.0", "3e1", "text"):
                    with self.assertRaises(ValueError) as caught:
                        sample_index(value, samples)
                    self.assertEqual(str(caught.exception), rules["integer_error"])
                with self.assertRaises(ValueError) as caught:
                    sample_index("-1", samples)
                self.assertEqual(str(caught.exception), rules["range_error"])
                if samples:
                    self.assertEqual(sample_index(str(rules["first"]), samples), samples[0])
                    self.assertEqual(sample_index(str(rules["last"]), samples), samples[-1])
        contiguous = lookup_rules(range(36000))
        self.assertEqual(contiguous["placeholder"], "0–35999")
        self.assertIsNone(contiguous["allowed_ids"])
        sparse = lookup_rules((4, 8, 19))
        self.assertFalse(sparse["contiguous"])
        self.assertEqual(sparse["placeholder"], "등록된 번호")
        self.assertEqual(sparse["allowed_ids"], [4, 8, 19])
        with self.assertRaises(ValueError) as caught:
            sample_index("5", (4, 8, 19))
        self.assertEqual(str(caught.exception), sparse["range_error"])

    def test_count_cache_uses_logical_records_and_refreshes_after_file_change(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "samples.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["apkname", "feature"])
                writer.writerow(["multiline\nprivate-id", 1])
                writer.writerow(["private-id-2", 0])
            app = Flask(__name__)
            app.config.update(SENSITIVITY_CSV=path, SENSITIVITY_SAMPLES=None)
            app.extensions["sensitivity_lock"] = RLock()
            with app.app_context():
                self.assertEqual(available_samples(), range(2))
                with patch.object(Path, "open", side_effect=AssertionError("Count should be cached")):
                    self.assertEqual(available_samples(), range(2))
                with path.open("a", newline="") as stream:
                    csv.writer(stream).writerow(["third", 1])
                self.assertEqual(available_samples(), range(3))
                app.config["SENSITIVITY_SAMPLES"] = (2, 0, 2, 999)
                self.assertEqual(available_samples(), (0, 2))
