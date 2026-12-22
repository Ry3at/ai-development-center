import unittest


class Arithmetic(unittest.TestCase):
    def test_add(self):
        from add import add
        self.assertEqual(add(-1, 4), 3)
        self.assertEqual(add(0, 0), 0)

    def test_multiply(self):
        from multiply import multiply
        self.assertEqual(multiply(3, 4), 12)
        self.assertEqual(multiply(-3, 4), -12)

    def test_total(self):
        from total import total
        self.assertEqual(total(2, 3, 7), 13)
        self.assertEqual(total(-1, 3, 7), 4)
