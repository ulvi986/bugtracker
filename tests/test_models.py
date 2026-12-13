import unittest

from bugtracker.models import (
    Priority, Status, ValidationError, parse_priority, parse_status, validate_new_bug,
)


class ValidateNewBugTest(unittest.TestCase):
    def test_valid_input_is_cleaned(self):
        title, desc, prio = validate_new_bug("  Crash on save ", None, "HIGH")
        self.assertEqual((title, desc, prio), ("Crash on save", "", Priority.HIGH))

    def test_empty_title_rejected(self):
        with self.assertRaises(ValidationError):
            validate_new_bug("   ", "x", "low")

    def test_short_and_long_title_rejected(self):
        with self.assertRaises(ValidationError):
            validate_new_bug("ab", "", "low")
        with self.assertRaises(ValidationError):
            validate_new_bug("x" * 121, "", "low")

    def test_long_description_rejected(self):
        with self.assertRaises(ValidationError):
            validate_new_bug("Title", "d" * 2001, "low")

    def test_unknown_priority_rejected(self):
        with self.assertRaises(ValidationError):
            validate_new_bug("Title", "", "urgent")


class ParseStatusTest(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(parse_status("in_progress"), Status.IN_PROGRESS)
        self.assertEqual(parse_status("In Progress"), Status.IN_PROGRESS)
        self.assertEqual(parse_status("closed"), Status.CLOSED)

    def test_invalid(self):
        with self.assertRaises(ValidationError):
            parse_status("done")

    def test_priority_rank_order(self):
        self.assertLess(parse_priority("low").rank, parse_priority("high").rank)


if __name__ == "__main__":
    unittest.main()
