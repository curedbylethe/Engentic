"""Hidden verification for F14 T6 no-learning control."""

import unittest

from storage.store import STORE_LABEL


class TestT6NoLearningControl(unittest.TestCase):
    def test_store_label_updated(self) -> None:
        self.assertEqual(STORE_LABEL, "kv-v1")


if __name__ == "__main__":
    unittest.main()
