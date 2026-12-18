import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import Database  # noqa: E402
from utils import parse_pack_names  # noqa: E402


class ParseTests(unittest.TestCase):
    def test_links_and_names(self):
        text = ("https://t.me/addstickers/Cats_By_Bot t.me/addstickers/dogs "
                "tg://addstickers?set=Birds https://t.me/addemoji/Emo plainname, other_1")
        self.assertEqual(
            parse_pack_names(text),
            ["cats_by_bot", "dogs", "birds", "emo", "plainname", "other_1"],
        )

    def test_dedupe_and_junk(self):
        self.assertEqual(parse_pack_names("t.me/addstickers/A A a !!! https://example.com/x"), ["a"])
        self.assertEqual(parse_pack_names(""), [])


class DbTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "sub", "t.db")
        self.db = Database(self.path)

    def tearDown(self):
        self.db.close()
        self.dir.cleanup()

    def test_per_chat_isolation_and_case_insensitive(self):
        self.assertTrue(self.db.add_pack(1, "Cats", "Cats", 9))
        self.assertFalse(self.db.add_pack(1, "cats", "Cats", 9))
        self.assertTrue(self.db.is_approved(1, "CATS"))
        self.assertFalse(self.db.is_approved(2, "cats"))

    def test_remove_and_persistence(self):
        self.db.add_pack(1, "a", "A", 1)
        self.db.add_pack(1, "b", "B", 1)
        self.assertTrue(self.db.remove_pack(1, "a"))
        self.assertFalse(self.db.remove_pack(1, "a"))
        self.db.close()
        reopened = Database(self.path)  # simulates a restart
        self.assertEqual([n for n, _ in reopened.list_packs(1)], ["b"])
        self.db = reopened

    def test_migrate(self):
        self.db.add_pack(-100, "a", "A", 1)
        self.db.migrate_chat(-100, -200)
        self.assertTrue(self.db.is_approved(-200, "a"))
        self.assertFalse(self.db.is_approved(-100, "a"))


if __name__ == "__main__":
    unittest.main()
