import unittest

from shipping import quote_shipping, shipping_fee


class TestShipping(unittest.TestCase):
    def test_orders_below_free_shipping_threshold_pay_standard_fee(self):
        self.assertEqual(shipping_fee(2500), 500)
        self.assertEqual(quote_shipping(2500), 500)
