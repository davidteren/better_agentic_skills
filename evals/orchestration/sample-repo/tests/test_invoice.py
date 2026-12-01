import unittest

from myapp.invoice import invoice_total, line_total, total


class InvoiceTest(unittest.TestCase):
    def test_line_total(self):
        self.assertEqual(line_total(3, 250), 750)

    def test_invoice_total_with_tax(self):
        self.assertEqual(invoice_total([(2, 500)], 10), 1100)

    def test_old_name_gives_the_same_total(self):
        self.assertEqual(total([(2, 500)], 10), 1100)


if __name__ == "__main__":
    unittest.main()
