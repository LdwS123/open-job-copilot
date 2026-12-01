import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'runner'))
import campaign  # noqa: E402

PROFILE = json.load(open(os.path.join(os.path.dirname(campaign.B), 'profile.example.json'), encoding='utf-8'))


class CampaignTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        campaign.STATE = self.tmp
        campaign.LOG = os.path.join(self.tmp, 'live.log')
        campaign.CLAIMS = os.path.join(self.tmp, 'claims.txt')

    def quiet(self, fn, *a, **k):
        buf = io.StringIO()
        with redirect_stdout(buf):
            r = fn(*a, **k)
        return r, buf.getvalue()

    def example(self, name):
        c = dict(campaign.DEFAULTS)
        c.update(json.load(open(os.path.join(campaign.EXDIR, name + '.json'), encoding='utf-8')))
        c['name'] = name
        return c

    def test_every_example_is_valid_or_only_lacks_consent(self):
        for f in os.listdir(campaign.EXDIR):
            c = self.example(f[:-5])
            bad = campaign.validate(c)
            if c['channel'] in campaign.OUTREACH:
                self.assertEqual(len(bad), 1, (f, bad))
                self.assertIn('user_authorized_outreach', bad[0])
            else:
                self.assertEqual(bad, [], f)

    def test_build_fills_everything_and_scopes(self):
        c = self.example('eu-small-ats')
        open(os.path.join(self.tmp, 'do_not_contact.txt'), 'w').write('# enemies\nEvilCorp\n')
        open(os.path.join(self.tmp, 'applied.txt'), 'w').write('Acme\n')
        out, _ = self.quiet(campaign.build, c, out_dir=self.tmp, prof=PROFILE)
        p = open(out, encoding='utf-8').read()
        self.assertNotRegex(p, r'\{\{\w+\}\}')
        self.assertIn('CAMPAIGN SCOPE (tag EUATS', p)
        self.assertIn('last 14 day(s)', p)
        self.assertIn('Recruitee', p)
        self.assertIn('campaign.py claim EUATS', p)
        self.assertIn('NEVER CONTACT (no form, no email, no message, nothing): EvilCorp', p)
        self.assertIn('ALREADY HANDLED (never again): Acme', p)
        self.assertIn('CHANNEL: FORMS', p)

    def test_outreach_needs_explicit_consent(self):
        c = self.example('yc-founder-email')
        with self.assertRaises(SystemExit):
            self.quiet(campaign.build, c, out_dir=self.tmp, prof=PROFILE)
        c['user_authorized_outreach'] = True
        out, _ = self.quiet(campaign.build, c, out_dir=self.tmp, prof=PROFILE)
        self.assertIn('CHANNEL: FOUNDER EMAIL', open(out, encoding='utf-8').read())

    def test_claim_is_one_company_one_agent(self):
        r1, o1 = self.quiet(campaign.claim, 'A1', 'Acme Inc.')
        r2, o2 = self.quiet(campaign.claim, 'B2', 'acme inc')
        self.assertEqual((r1, r2), (0, 1))
        self.assertTrue(o1.startswith('OK'))
        self.assertIn('claimed by A1', o2)

    def test_claim_refuses_done_and_do_not_contact(self):
        open(campaign.LOG, 'w').write('10:00:00 [X] EMAIL SENT Globex | Jane, CEO | jane@globex.com | cv=x.pdf\n')
        open(os.path.join(self.tmp, 'do_not_contact.txt'), 'w').write('Initech\n')
        self.assertEqual(self.quiet(campaign.claim, 'A1', 'Globex')[0], 1)
        r, o = self.quiet(campaign.claim, 'A1', 'Initech')
        self.assertEqual(r, 1)
        self.assertIn('do_not_contact', o)
        self.assertEqual(self.quiet(campaign.claim, 'bad tag', 'Hooli')[0], 2)

    def test_status_counts_per_tag_including_continuation_lines(self):
        open(campaign.LOG, 'w').write(
            '10:00:00 [A1] --- run started ---\n'
            '10:01:00 [A1] GATE OK FORM | Acme | SDR | cv=a.pdf\n'
            '10:01:05 [A1] CONFIRMED Acme | SDR | posted=2026-12-01 | https://jobs.lever.co/acme/1\n'
            '10:02:00 [B2] CONFIRMED Other | AM | posted=unknown | https://x\n'
            '10:03:00 [A1] Final report\n'
            'SKIPPED Foo | too old\n'
            'BLOCKED Bar | captcha | https://bar\n')
        _, o = self.quiet(campaign.status, 'A1')
        self.assertIn('CONFIRMED 1', o)
        self.assertIn('GATE OK 1', o)
        self.assertIn('SKIPPED 1', o)
        self.assertIn('BLOCKED 1', o)
        self.assertIn('ALERT', o)  # the captcha line is surfaced

    def test_bad_campaigns_are_rejected(self):
        c = dict(campaign.DEFAULTS, tag='lower', channel='fax', roles=[], locations=['x'], sources=['nowhere'])
        bad = ' '.join(campaign.validate(c))
        for word in ('tag', 'channel', 'roles', 'unknown sources'):
            self.assertIn(word, bad)


if __name__ == '__main__':
    unittest.main()
