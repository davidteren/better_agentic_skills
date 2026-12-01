import unittest

from myapp.export import to_csv


class ExportTest(unittest.TestCase):
    def test_one_row(self):
        self.assertEqual(to_csv([("Nut", 2, 150)]), "Nut,2,3.00\n")


if __name__ == "__main__":
    unittest.main()
