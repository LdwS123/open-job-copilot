#!/usr/bin/env python3
"""Targeted application campaigns: say WHAT you want, get one agent that does exactly that.

Set them up from Claude Code with  /campaign  (it interviews you and writes the file), or by hand:

    python3 -I campaign.py list                     # your campaigns + the examples
    python3 -I campaign.py build <name>             # checks the campaign, writes prompt_<name>.txt, prints a summary
    python3 -I campaign.py launch <name>            # build + start one Claude-in-Chrome agent in the background
    python3 -I campaign.py status [TAG]             # honest counts from live.log (confirmed, sent, blocked, skipped)
    python3 -I campaign.py claim <TAG> <company>    # used BY the agents: one company, one agent, across parallel runs
    python3 -I campaign.py notify <TAG> <company> <need> <url>   # used BY the agents in hand-off mode: pings you

A campaign is a small JSON file in campaigns/<name>.json (git-ignored, it is yours). Copy one from campaigns/examples/.
Three channels:
  forms              apply on the company's own ATS form (Ashby, Greenhouse, Lever, Workable, Recruitee, Teamtailor...)
  founder_email      email the founder / hiring lead with a tailored CV (needs "user_authorized_outreach": true)
  linkedin_founders  message founders who are ALREADY 1st-degree connections (needs "user_authorized_outreach": true)

Hand-off mode ("handoff": true, for sites with captchas or logins: banks, big corporates on Workday, Taleo...): the agent
fills everything, then pings you and leaves the tab open. YOU solve the captcha / sign in / create the account yourself;
the agent never does, never types a password, and picks the form back up once your part is done.
"""
import argparse, json, os, re, shutil, subprocess, sys, time
try:
    import fcntl
except ImportError:  # Windows: no advisory lock, claims still work for a single agent
    fcntl = None

B = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(B)
CDIR = os.path.join(B, 'campaigns')
EXDIR = os.path.join(CDIR, 'examples')
LOG = os.environ.get('JOB_LIVE_LOG') or os.path.join(B, 'live.log')
CLAIMS = os.environ.get('JOB_CLAIMS') or os.path.join(B, 'claims.txt')
STATE = os.environ.get('JOB_STATE_DIR') or B  # applied.txt, do_not_contact.txt
sys.path.insert(0, B)
from sanitize import clean  # noqa: E402

CHANNELS = {'forms': 'campaign_forms.md', 'founder_email': 'founder_email.md', 'linkedin_founders': 'linkedin_founders.md'}
OUTREACH = {'founder_email', 'linkedin_founders'}

# Where an agent can look. Keys are what a campaign lists in "sources"; values are what the agent is told.
SOURCES = {
    'boards_json': 'the ~1,100 company boards in boards.json (Ashby / Greenhouse / Lever slugs): query their public APIs below',
    'ashby': 'Ashby: https://api.ashbyhq.com/posting-api/job-board/<slug> (JSON, publishedAt) then the jobs.ashbyhq.com form',
    'greenhouse': 'Greenhouse: https://boards-api.greenhouse.io/v1/boards/<slug>/jobs?content=true (first_published, NEVER updated_at)',
    'lever': 'Lever: https://api.lever.co/v0/postings/<slug>?mode=json (createdAt; EU companies: api.eu.lever.co)',
    'workable': 'Workable: apply.workable.com/<slug> (JSON: apply.workable.com/api/v1/widget/accounts/<slug>), search jobs.workable.com by country; max 1 request every 2 s',
    'recruitee': 'Recruitee: <slug>.recruitee.com (JSON: <slug>.recruitee.com/api/offers/, published_at); find companies with a web search like site:recruitee.com <role> <city>',
    'teamtailor': 'Teamtailor: <slug>.teamtailor.com/jobs (RSS: /jobs.rss); find companies with a web search like site:teamtailor.com <role> <city>',
    'smartrecruiters': 'SmartRecruiters: https://api.smartrecruiters.com/v1/companies/<slug>/postings',
    'welcometothejungle': 'Welcome to the Jungle (welcometothejungle.com/en/jobs): French / European startups, then apply on the company form it links to',
    'remote_boards': 'remote boards (public listings, no account): weworkremotely.com, remoteok.com, remotive.com, himalayas.app, workingnomads.com, jobicy.com, startup.jobs; always apply on the company\'s own form',
    'yc': 'Y Combinator companies that are hiring: https://yc-oss.github.io/api/companies/hiring.json and ycombinator.com/companies/<slug> (read only). YC\'s own apply system caps how many applications a person may send: prefer the company\'s own ATS form, or the founder_email channel',
    'company_careers': 'the company\'s own careers page, opened in Chrome and read like a human when an API fails',
    'linkedin_connections': 'the user\'s OWN 1st-degree LinkedIn connections list (linkedin.com/mynetwork/invite-connect/connections/), read only',
}

DEFAULTS = {'goal': '', 'avoid': ['senior', 'staff', 'principal', 'head of', 'director', 'vp'], 'max_age_days': 2,
            'remote_max_age_days': 30, 'sources': ['boards_json', 'company_careers'], 'companies': [], 'skip_companies': [],
            'extra_rules': [], 'target_count': 15, 'budget_tool_calls': 400, 'max_per_company': 20, 'salary_answer': '',
            'user_authorized_outreach': False, 'report_language': '', 'handoff': False, 'handoff_wait_min': 15}


# ---------------------------------------------------------------- files
def _read(p, default=''):
    try:
        with open(p, encoding='utf-8') as f:
            return f.read()
    except OSError:
        return default


def profile():
    p = os.path.join(ROOT, 'profile.json')
    if not os.path.exists(p):
        sys.exit('profile.json is missing: run /onboard in Claude Code (or python3 setup.py) first.')
    return json.load(open(p, encoding='utf-8'))


def campaign_path(name):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', name):
        sys.exit('campaign name: letters, digits, - and _ only')
    for d in (CDIR, EXDIR):
        p = os.path.join(d, name + '.json')
        if os.path.exists(p):
            return p
    sys.exit(f'no campaign {name!r}: create runner/campaigns/{name}.json (run /campaign in Claude Code, or copy one from campaigns/examples/)')


def load(name):
    c = dict(DEFAULTS)
    c.update(json.load(open(campaign_path(name), encoding='utf-8')))
    c['name'] = name
    return c


def validate(c):
    """Return a list of problems; an empty list means the campaign can run."""
    bad = []
    if not re.fullmatch(r'[A-Z][A-Z0-9]{0,7}', str(c.get('tag', ''))):
        bad.append('tag: 1-8 capital letters/digits, starting with a letter (e.g. "C1", "DUBSDR")')
    if c.get('channel') not in CHANNELS:
        bad.append('channel: one of ' + ', '.join(CHANNELS))
    for k in ('roles', 'locations'):
        if not isinstance(c.get(k), list) or not c[k]:
            bad.append(f'{k}: a non-empty list')
    unknown = [s for s in c.get('sources', []) if s not in SOURCES]
    if unknown:
        bad.append('unknown sources ' + ', '.join(unknown) + ' (known: ' + ', '.join(SOURCES) + ')')
    if c.get('channel') in OUTREACH and c.get('user_authorized_outreach') is not True:
        bad.append(f'channel {c.get("channel")} sends messages in your name: set "user_authorized_outreach": true only if YOU decided it')
    if c.get('channel') == 'linkedin_founders' and 'linkedin_connections' not in c.get('sources', []):
        bad.append('channel linkedin_founders needs "linkedin_connections" in sources')
    if not isinstance(c.get('handoff'), bool):
        bad.append('handoff: true or false')
    for k in ('max_age_days', 'remote_max_age_days', 'target_count', 'budget_tool_calls', 'max_per_company', 'handoff_wait_min'):
        if not isinstance(c.get(k), int) or c[k] < 1:
            bad.append(f'{k}: a positive whole number')
    return bad


# ---------------------------------------------------------------- ledger
DONE_RX = re.compile(r'\b(CONFIRMED|EMAIL SENT|LINKEDIN MSG SENT)\s+([^|\n]{2,60}?)\s*\|')
CLAIM_RX = re.compile(r'^CLAIM\s+([^|\n]{2,60}?)\s*\|\s*agent=(\w+)')


def key(name):
    return re.sub(r'[^a-z0-9]', '', clean(name, 60).lower())


def handled():
    """{normalised company: what happened} from applied.txt, every CONFIRMED / EMAIL SENT / LINKEDIN MSG SENT line in
    live.log, and every CLAIM. One company = one application or message, across runs and parallel agents."""
    out = {}
    for ln in _read(os.path.join(STATE, 'applied.txt')).splitlines():
        if ln.strip():
            out.setdefault(key(ln), ('applied.txt', ln.strip()))
    for m in DONE_RX.finditer(_read(LOG)):
        out.setdefault(key(m.group(2)), (m.group(1), m.group(2).strip()))
    for ln in _read(CLAIMS).splitlines():
        m = CLAIM_RX.match(ln.strip())
        if m:
            out.setdefault(key(m.group(1)), ('claimed by ' + m.group(2), m.group(1).strip()))
    out.pop('', None)
    return out


def do_not_contact():
    return [l.strip() for l in _read(os.path.join(STATE, 'do_not_contact.txt')).splitlines() if l.strip() and not l.startswith('#')]


def claim(tag, company):
    """Atomic: print OK and record the claim, or print TAKEN and exit 1."""
    if not re.fullmatch(r'[A-Z][A-Z0-9]{0,7}', tag):
        print('BAD TAG'); return 2
    name = clean(company, 60)
    k = key(name)
    if not k:
        print('BAD COMPANY'); return 2
    with open(CLAIMS, 'a+', encoding='utf-8') as f:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            if k in {key(x) for x in do_not_contact()}:
                print(f'TAKEN {name} (on do_not_contact.txt: never contact)'); return 1
            prev = handled().get(k)
            if prev:
                print(f'TAKEN {name} ({prev[0]}: {prev[1]})'); return 1
            f.write(f'CLAIM {name} | agent={tag} | {time.strftime("%Y-%m-%dT%H:%M:%S")}\n')
            f.flush()
            print(f'OK {name} is yours ({tag})'); return 0
        finally:
            if fcntl:
                fcntl.flock(f, fcntl.LOCK_UN)


# ---------------------------------------------------------------- prompt
def fill(t, prof):
    return re.sub(r'\{\{(\w+)\}\}', lambda m: str(prof.get(m.group(1), m.group(0))), t)


def scope_block(c, prof):
    L = lambda xs: ', '.join(str(x) for x in xs) if xs else 'none'
    src = '\n'.join(f'  - {SOURCES[s]}' for s in c['sources'])
    salary = c['salary_answer'] or prof.get('default_salary_answer', 'Negotiable / open to discuss')
    lines = [
        f'=== CAMPAIGN SCOPE (tag {c["tag"]}, campaign "{c["name"]}", channel {c["channel"]}). This block OVERRIDES the default freshness rule above. ===',
        f'What the user asked for, in their words: {c["goal"] or "(see the fields below)"}',
        f'Roles to target: {L(c["roles"])}.',
        f'Never: {L(c["avoid"])} (plus everything in the person\'s avoid list).',
        f'Places: {L(c["locations"])}. Work authorization answers come ONLY from profile.json, whatever the place.',
        f'Freshness: postings published in the last {c["max_age_days"]} day(s), newest first; postings that say remote may be up to {c["remote_max_age_days"]} days old. Unknown date: say posted=unknown, never guess.',
        f'Target companies to try first: {L(c["companies"])}.' if c['companies'] else 'Target companies: find them yourself from the sources below.',
        'Where to look (in this order):\n' + src,
        f'Salary questions: "{salary}". Report every value you typed.',
    ]
    if c['skip_companies']:
        lines.append(f'Skip these companies: {L(c["skip_companies"])}.')
    for r in c['extra_rules']:
        lines.append('Extra rule from the user: ' + str(r))
    lines.append(f'EFFORT: aim for {c["target_count"]} done ({"CONFIRMED" if c["channel"] == "forms" else "SENT"} lines). Budget {c["budget_tool_calls"]} tool calls in total, at most {c["max_per_company"]} per company. A failing API or page is never a reason to stop: switch to Chrome or to the next source. Stop early only when every source is truly exhausted, and say so.')
    return '\n'.join(lines)


def handoff_block(c):
    """Hand-off mode: the human does the parts a bot must not (captcha, login, account, codes); the agent does the rest."""
    if not c['handoff']:
        return ''
    t, w = c['tag'], c['handoff_wait_min']
    return f'''

=== HAND-OFF MODE (the user chose it: they are at the computer and will do the human-only steps). It replaces the
"captcha / login / account = BLOCKED" rule for this campaign, and ONLY in the way described here. ===
You still NEVER solve or bypass a captcha, NEVER type a password or a verification code, NEVER create an account, NEVER
click "sign in with Google/LinkedIn". The user does those steps in the tab; you do everything else.
A. Login, account creation, email/SMS code BEFORE the form: open the apply page, then hand off (step C) with need
   "sign in or create your account". When the tab shows the user is signed in, fill the form as usual.
B. Captcha ON the form (usually next to Submit): fill every field, upload the tailored CV, run the quality gate and print
   GATE OK as usual, then hand off with need "solve the captcha, then click Submit yourself" (captcha answers expire in
   about 2 minutes, so the person who solves it submits). Do NOT click Submit on that form yourself.
C. Hand off = run  python3 -I campaign.py notify {t} "<Company>" "<need>" "<page URL>"  then print one line:
   HANDOFF <Company> | <need> | <page URL>
   Leave that tab open and untouched. Do not sit idle: go on with the next company in a NEW tab.
D. Between companies, look at each waiting tab (read only, no clicks). Signed in -> continue (A). Success / thank-you
   page after the user's Submit -> CONFIRMED <Company> | <role> | posted=<date or unknown> | <URL> (only with that page in
   front of you). Still waiting after {w} minutes -> BLOCKED <Company> | hand-off not done | <URL> and keep the tab open.
E. Before the final report, look at every waiting tab one last time. List the ones still waiting under HANDOFF PENDING.
'''


def build(c, out_dir=None, prof=None):
    prof = prof if prof is not None else profile()
    bad = validate(c)
    if bad:
        sys.exit('campaign not valid:\n  - ' + '\n  - '.join(bad))
    tmpl = _read(os.path.join(B, 'prompt_template.md'))
    rules = ''.join(_read(os.path.join(B, 'rules', f)) + '\n' for f in ('speed_rules.md', 'human_voice.md', 'ats_tailoring.md', CHANNELS[c['channel']]))
    done = sorted({v[1] for v in handled().values()}, key=str.lower)
    dnc = do_not_contact()
    lang = c['report_language'] or prof.get('report_language', 'English')
    tmpl = '\n'.join(l for l in tmpl.splitlines() if 'placeholders from `profile.json`' not in l)
    prompt = (fill(tmpl, prof) + '\n\n' + rules + '\n' + scope_block(c, prof) + handoff_block(c)
              + f'\n\nONE COMPANY, ONE AGENT: before working on a company run  python3 -I campaign.py claim {c["tag"]} "<Company>"  in the runner folder. '
                'Continue ONLY if it prints OK. If it prints TAKEN, skip the company at once (another agent or an earlier run has it).'
              + '\n\nNEVER CONTACT (no form, no email, no message, nothing): ' + (', '.join(clean(x, 60) for x in dnc) or 'none')
              + '\n\nALREADY HANDLED (never again): ' + (', '.join(clean(x, 60) for x in done) or 'none')
              + f'\n\nFINAL REPORT in {lang}: the done list (company | role or person | city | posting age | CV file | values typed), '
                'BLOCKED (reason + URL), SKIPPED (reason), and one honest total line. Never round up. Finish with the line: --- campaign done ---\n')
    out = os.path.join(out_dir or B, f'prompt_{c["name"]}.txt')
    with open(out, 'w', encoding='utf-8') as f:
        f.write(prompt)
    left = sorted(set(re.findall(r'\{\{(\w+)\}\}', prompt)))
    print(f'built {out} ({len(prompt):,} chars)')
    print(f'  tag {c["tag"]} | channel {c["channel"]} | roles {", ".join(c["roles"])} | places {", ".join(c["locations"])}')
    print(f'  freshness {c["max_age_days"]} d (remote {c["remote_max_age_days"]} d) | sources {", ".join(c["sources"])} | target {c["target_count"]}')
    print(f'  ledger: {len(done)} companies already handled, {len(dnc)} on do_not_contact.txt')
    if c['handoff']:
        print(f'  hand-off mode ON: stay near the computer; captchas / logins come to you (waits {c["handoff_wait_min"]} min each)')
    if left:
        print('  WARNING profile.json is missing: ' + ', '.join(left))
    return out


def running():
    try:
        r = subprocess.run(['pgrep', '-f', '^claude --chrome'], capture_output=True, text=True)
        return len(r.stdout.split())
    except OSError:
        return 0


def launch(c):
    build(c)
    if not shutil.which('claude'):
        sys.exit('the `claude` CLI is not on PATH: install Claude Code first (https://claude.com/claude-code)')
    n = running()
    if n >= 3:
        print(f'note: {n} agents already running; each one draws on the same plan limit, so results will not scale linearly')
    subprocess.Popen(['./launch.sh', c['name'], c['tag']], cwd=B, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    print(f'launched [{c["tag"]}]. Watch:  tail -f runner/live.log | grep -E "CONFIRMED|SENT|BLOCKED|HANDOFF|limit"')
    print(f'         counts: python3 -I runner/campaign.py status {c["tag"]}')


# ---------------------------------------------------------------- status
KINDS = ('CONFIRMED', 'EMAIL SENT', 'LINKEDIN MSG SENT', 'GATE OK', 'HANDOFF', 'BLOCKED', 'SKIPPED', 'NOEMAIL')
LINE_RX = re.compile(r'^\d\d:\d\d:\d\d \[(\w+)\] ?(.*)$')


def status(tag=None):
    counts, done, alerts, cur, finished, waiting = {k: 0 for k in KINDS}, [], [], None, False, {}
    for ln in _read(LOG).splitlines():
        m = LINE_RX.match(ln)
        if m:
            cur, text = m.group(1), m.group(2)
        else:
            text = ln  # continuation of a multi-line message from the same agent
        if tag and cur != tag:
            continue
        t = text.strip().lstrip('-*> ').strip()
        if t.startswith('--- run finished'):
            finished = True
        for k in KINDS:
            if t.startswith(k + ' ') or t.startswith(k + ' |'):
                counts[k] += 1
                if k in ('CONFIRMED', 'EMAIL SENT', 'LINKEDIN MSG SENT'):
                    done.append(t[:160])
                co = key(t[len(k):].split('|')[0])
                if k == 'HANDOFF':
                    waiting[co] = t[:200]
                elif k in ('CONFIRMED', 'BLOCKED', 'SKIPPED'):
                    waiting.pop(co, None)
                break
        if re.search(r"hit your .*limit|usage limit|captcha|unusual activity|security check", t, re.I):
            alerts.append(t[:160])
    who = f'[{tag}]' if tag else 'all agents'
    print(f'{who}: ' + ' | '.join(f'{k} {v}' for k, v in counts.items()))
    sent = counts['CONFIRMED'] + counts['EMAIL SENT'] + counts['LINKEDIN MSG SENT']
    if sent > counts['GATE OK']:
        print(f'  check: {sent} done lines but only {counts["GATE OK"]} GATE OK lines; verify the extra ones in your inbox before counting them')
    for d in done:
        print('  ' + d)
    for w in waiting.values():
        print('  WAITING FOR YOU ' + w)
    for a in alerts[-5:]:
        print('  ALERT ' + a)
    if tag:
        print('  run finished' if finished else '  still running (or never started: check runner/apply_*_final.out)')
    return 0


# ---------------------------------------------------------------- hand-off ping
def notify(tag, company, need, url, platform=None):
    """Desktop notification for the human part of a hand-off. Values come from web pages, so they are only ever passed
    as separate argv items (never pasted into a script). Always returns 0: the HANDOFF log line is the record."""
    if not re.fullmatch(r'[A-Z][A-Z0-9]{0,7}', tag):
        print('BAD TAG'); return 2
    title = f'Job copilot [{tag}]: your turn'
    msg = f'{clean(company, 60)}: {clean(need, 80)}. The Chrome tab is open: do that step, the agent finishes the rest.'
    platform = platform or sys.platform
    cmd = None
    if platform == 'darwin' and shutil.which('osascript'):
        cmd = ['osascript', '-e', 'on run argv', '-e',
               'display notification (item 2 of argv) with title (item 1 of argv) sound name "Glass"', '-e', 'end run', title, msg]
    elif platform.startswith('linux') and shutil.which('notify-send'):
        cmd = ['notify-send', '--', title, msg]
    ok = False
    if cmd:
        try:
            ok = subprocess.run(cmd, capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
    print(('NOTIFIED ' if ok else 'NOT NOTIFIED (no desktop notifications here; the HANDOFF line in live.log is enough) ')
          + f'{clean(company, 60)} | {clean(need, 80)} | {clean(url, 300)}')
    return 0


def list_campaigns():
    for d, label in ((CDIR, 'yours'), (EXDIR, 'examples')):
        names = sorted(f[:-5] for f in os.listdir(d) if f.endswith('.json')) if os.path.isdir(d) else []
        print(f'{label}: ' + (', '.join(names) or '(none)'))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list')
    for c in ('build', 'launch'):
        sub.add_parser(c).add_argument('name')
    s = sub.add_parser('status'); s.add_argument('tag', nargs='?')
    k = sub.add_parser('claim'); k.add_argument('tag'); k.add_argument('company')
    n = sub.add_parser('notify')
    for x in ('tag', 'company', 'need', 'url'):
        n.add_argument(x)
    a = ap.parse_args(argv)
    if a.cmd == 'list':
        return list_campaigns()
    if a.cmd == 'build':
        build(load(a.name)); return 0
    if a.cmd == 'launch':
        launch(load(a.name)); return 0
    if a.cmd == 'status':
        return status(a.tag)
    if a.cmd == 'notify':
        return notify(a.tag, a.company, a.need, a.url)
    return claim(a.tag, a.company)


if __name__ == '__main__':
    sys.exit(main())
