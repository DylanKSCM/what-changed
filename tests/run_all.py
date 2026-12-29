#!/usr/bin/env python3
"""Run every test:  python tests/run_all.py"""
import sys
import unittest
from pathlib import Path

if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent)))
    sys.exit(not result.wasSuccessful())
