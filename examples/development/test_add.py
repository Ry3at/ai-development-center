"""Tests for add.main using only the Python standard library unittest module."""

import io
import unittest
from contextlib import redirect_stdout

from add import main


class TestAddMain(unittest.TestCase):
    def run_main(self, argv):
        """Invoke add.main in-process, capturing stdout; return (exit_code, output)."""
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()

    def test_add_two_positive_integers(self):
        code, output = self.run_main(["add", "3", "5"])
        self.assertEqual(code, 0)
        self.assertEqual(output, "8\n")

    def test_add_two_negative_integers(self):
        code, output = self.run_main(["add", "-3", "-5"])
        self.assertEqual(code, 0)
        self.assertEqual(output, "-8\n")

    def test_add_mixed_sign_integers(self):
        code, output = self.run_main(["add", "10", "-3"])
        self.assertEqual(code, 0)
        self.assertEqual(output, "7\n")

    def test_add_with_explicit_plus_sign(self):
        code, output = self.run_main(["add", "+3", "+5"])
        self.assertEqual(code, 0)
        self.assertEqual(output, "8\n")

    def test_subtract(self):
        code, output = self.run_main(["add", "--subtract", "10", "3"])
        self.assertEqual(code, 0)
        self.assertEqual(output, "7\n")

    def test_subtract_with_negative_operands(self):
        code, output = self.run_main(["add", "--subtract", "-5", "-10"])
        self.assertEqual(code, 0)
        self.assertEqual(output, "5\n")

    def test_no_arguments_returns_nonzero(self):
        code, _ = self.run_main(["add"])
        self.assertNotEqual(code, 0)

    def test_wrong_argument_count_for_add_returns_nonzero(self):
        code, _ = self.run_main(["add", "3"])
        self.assertNotEqual(code, 0)

    def test_wrong_argument_count_for_subtract_returns_nonzero(self):
        code, _ = self.run_main(["add", "--subtract", "3"])
        self.assertNotEqual(code, 0)

    def test_non_integer_operand_returns_nonzero(self):
        code, _ = self.run_main(["add", "3", "x"])
        self.assertNotEqual(code, 0)

    def test_unknown_flag_returns_nonzero(self):
        code, _ = self.run_main(["add", "--foo", "1", "2"])
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
