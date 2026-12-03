import unittest
from orders.machine import Order
class TestOrder(unittest.TestCase):
    def test_initial(self):
        self.assertEqual(Order().state, 'draft')
