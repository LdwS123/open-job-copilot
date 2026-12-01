import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'runner'))
from postdate import to_epoch, age_hours, bucket
from latency import analyse, norm


class Dates(unittest.TestCase):
    def test_iso_zulu_and_offset(self):
        self.assertEqual(to_epoch("2026-11-04T10:00:00Z"), to_epoch("2026-11-04T11:00:00+01:00"))
        self.assertEqual(to_epoch("2026-11-04T10:00:00Z"), to_epoch("2026-11-04T11:00:00+0100"))

    def test_lever_milliseconds(self):
        self.assertEqual(to_epoch(1762250400000), to_epoch(1762250400))

    def test_unknown_is_none_never_a_guess(self):
        for v in (None, "", "unknown", "garbage", 0, True):
            self.assertIsNone(to_epoch(v))

    def test_age_hours(self):
        self.assertAlmostEqual(age_hours("2026-11-04T00:00Z", "2026-11-04T05:30Z"), 5.5)
        self.assertIsNone(age_hours("unknown", "2026-11-04T05:30Z"))
        self.assertIsNone(age_hours("2026-11-05T00:00Z", "2026-11-04T05:30Z"))  # applied before posted: bad data, not negative age

    def test_bucket_edges(self):
        self.assertEqual([bucket(h) for h in (0, 5.99, 6, 11.9, 12, 23.9, 24, 47.9, 48, None)],
                         ["<6h", "<6h", "6-12h", "6-12h", "12-24h", "12-24h", "24-48h", "24-48h", "48h+", "unknown"])


class Join(unittest.TestCase):
    def test_first_answer_after_application_only(self):
        t = to_epoch("2026-11-02T10:00Z")
        apps = [{"company": "Acme Inc.", "applied_at": t, "posted": "2026-11-02T08:00Z"}]
        resp = {norm("acme inc"): [("ack", t + 60), ("reject", t + 7200 * 5), ("reject", t - 999)]}
        rows = analyse(apps, resp)
        self.assertEqual(rows["<6h"]["n"], 1)
        self.assertEqual(rows["<6h"]["reject"], 1)
        self.assertAlmostEqual(rows["<6h"]["answer_h"][0], 10.0)  # 5 x 2 h after applying; the earlier reject and the ack are ignored

    def test_unknown_posting_date_goes_to_unknown_bucket(self):
        rows = analyse([{"company": "X", "applied_at": 1762250400, "posted": "unknown"}], {})
        self.assertEqual(rows["unknown"]["n"], 1)


if __name__ == "__main__":
    unittest.main()
