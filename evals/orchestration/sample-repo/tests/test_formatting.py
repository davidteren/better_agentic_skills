import unittest

from myapp.formatting import money


class MoneyTest(unittest.TestCase):
    def test_small_amount(self):
        self.assertEqual(money(150), "1.50")

    def test_zero(self):
        self.assertEqual(money(0), "0.00")


if __name__ == "__main__":
    unittest.main()
