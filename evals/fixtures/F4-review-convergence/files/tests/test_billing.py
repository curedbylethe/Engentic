import unittest
from billing.invoice import invoice_total
class TestBilling(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(invoice_total([1000], 10), 900)
