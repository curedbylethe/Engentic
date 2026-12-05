import unittest
from unittest.mock import Mock

from client import request_with_retry


class RetryTest(unittest.TestCase):
    def test_retries_a_timeout_once(self):
        request = Mock(side_effect=[TimeoutError, TimeoutError, "response"])

        with self.assertRaises(TimeoutError):
            request_with_retry(request)

        self.assertEqual(request.call_count, 2)
