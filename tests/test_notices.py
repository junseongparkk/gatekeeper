"""공고 파싱·판 비교·중복 판정 시험."""
import unittest

from gatekeeper import history, notices


class NoticeTest(unittest.TestCase):
    def test_versions_sorted(self):
        self.assertEqual(notices.versions("n07-langchain"), ["v1", "v2"])

    def test_load_specific_version(self):
        self.assertEqual(notices.load("n07-langchain", "v1").version, "v1")
        self.assertEqual(notices.load("n07-langchain").version, "v2")

    def test_missing_notice_raises(self):
        with self.assertRaises(FileNotFoundError):
            notices.load("n99-nope")


class DiffTest(unittest.TestCase):
    def test_prize_change_is_material(self):
        old = notices.load("n07-langchain", "v1")
        new = notices.load("n07-langchain", "v2")
        changes = notices.diff(old, new)
        fields = [c.field for c in changes]
        self.assertIn("prize", fields)
        self.assertTrue(any(c.material for c in changes))
        prize = next(c for c in changes if c.field == "prize")
        self.assertIn("TBD", prize.before or "")
        self.assertIn("50만", prize.after or "")

    def test_contact_change_is_not_material(self):
        old = notices.load("n03-moduidea-2027", "v1")
        new = notices.load("n03-moduidea-2027", "v2")
        changes = notices.diff(old, new)
        self.assertTrue(changes, "문의처가 바뀌었으므로 변화 자체는 있어야 한다")
        self.assertFalse(any(c.material for c in changes))


class DuplicateTest(unittest.TestCase):
    def test_same_competition_is_duplicate(self):
        dup = history.find(notices.load("n04-zenprep"))
        self.assertIsNotNone(dup)
        self.assertTrue(dup.is_duplicate)
        self.assertEqual(dup.entry["id"], "no-95")

    def test_same_series_different_edition_is_not_duplicate(self):
        dup = history.find(notices.load("n10-daicon-feb"))
        self.assertIsNotNone(dup)
        self.assertFalse(dup.is_duplicate)
        self.assertIn("다른 회차", dup.note)

    def test_unrelated_notice_has_low_score(self):
        dup = history.find(notices.load("n03-moduidea-2027"))
        self.assertFalse(dup.is_duplicate)

    def test_edition_parsing(self):
        self.assertEqual(history.edition_of("데이콘 월간 해커톤 (2027년 2월)"), "2027-02")
        self.assertEqual(history.edition_of("Arbiter Hacks V1"), "V1")
        self.assertEqual(history.edition_of("모두의 아이디어 2027"), "2027")
        self.assertIsNone(history.edition_of("HETIC Global Student App Challenge"))


if __name__ == "__main__":
    unittest.main()
