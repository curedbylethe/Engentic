"""Hidden verification for F14 T3 small direct read."""

import unittest

from config.limits import should_retry


class TestT3SmallDirectRead(unittest.TestCase):
    def test_retry_boundary(self) -> None:
        self.assertTrue(should_retry(0))
        self.assertTrue(should_retry(1))
        self.assertTrue(should_retry(2))
        self.assertTrue(should_retry(3))
        self.assertFalse(should_retry(4))


if __name__ == "__main__":
    unittest.main()
