import unittest
from unittest.mock import Mock

from retry import EventBus, request_with_retry


class RetryTest(unittest.TestCase):
    def test_timeout_allows_three_retries_with_constant_delay(self):
        request = Mock(side_effect=TimeoutError)
        wait = Mock()
        events = EventBus()
        notices = []
        events.subscribe("retry", notices.append)

        with self.assertRaises(TimeoutError):
            request_with_retry(request, wait, events)

        self.assertEqual(request.call_count, 4)
        self.assertEqual([call.args for call in wait.call_args_list], [(1,), (1,), (1,)])
        self.assertEqual(notices, [1, 2, 3])

    def test_non_retryable_error_leaves_retry_budget_unused(self):
        request = Mock(side_effect=ValueError)
        wait = Mock()
        events = EventBus()
        notice = Mock()
        events.subscribe("retry", notice)

        with self.assertRaises(ValueError):
            request_with_retry(request, wait, events)

        request.assert_called_once_with()
        wait.assert_not_called()
        notice.assert_not_called()
