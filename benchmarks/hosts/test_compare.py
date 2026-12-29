"""Run with python -m unittest discover -s benchmarks/hosts."""

import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from compare import digest, measure


class DriverTest(unittest.TestCase):
    def test_samples_exclude_startup_and_warmups(self):
        host = """
import sys
for i, line in enumerate(sys.stdin, 1):
    mode, code = line.split("\\t")
    result = 333283335000 if "sum" in code else 42
    print(-i if mode == "fresh" else i, result, sep="\\t", flush=True)
"""
        samples = measure(
            [sys.executable, "-c", host], Namespace(warmup=2, samples=3, fresh=2)
        )
        self.assertEqual(len(samples["startup"]), 1)
        self.assertEqual(samples["hello"], [4, 5, 6])
        self.assertEqual(samples["cpu"], [9, 10, 11])
        self.assertEqual(samples["fresh"], [-13, -14])

    def test_wrong_result_fails_even_during_startup(self):
        with self.assertRaisesRegex(RuntimeError, "expected 42"):
            measure([sys.executable, "-c", "input(); print('1\\t43')"], Namespace())

    def test_rejects_placeholder_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "boomslang.wasm"
            path.write_bytes(b"placeholder")
            with self.assertRaises(ValueError):
                digest(path)
