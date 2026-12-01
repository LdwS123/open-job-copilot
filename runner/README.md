# Runner: nonstop application agents

```bash
python3 setup.py                               # asks who you are and WHAT YOU ARE LOOKING FOR (roles, level,
                                               # what to avoid, places, authorization); writes profile.json + config.json (git-ignored)
                                               # (or by hand: cp ../profile.example.json ../profile.json; cp config.example.json config.json)
cp ../boards.json boards.json                  # optional local copy
./run_all.sh                                   # watcher + supervisor + caffeinate
touch STOP                                     # stops the supervisor
```

- `supervisor.py`: keeps `MAXPAR` Claude-in-Chrome agents running (default 4), builds each prompt from
  `prompt_template.md` + `rules/` + a **duplicate ledger** (`applied.txt` plus every `CONFIRMED <company> | <role>` line found in `live.log`)
  + the priority queue + a rotating focus (`focus.example.json`). Agents run on Sonnet (`AGENT_MODEL` to change).
- `watcher.py`: polls Ashby / Greenhouse / Lever boards and queues only NEW matching postings (freshness).
- `livefilter.py`: turns the agent stream into a readable `live.log` (owner-only files, typed form values are never logged; set `AGENT_DEBUG=1` to also keep the raw transcript) that the ledger parses.
- Detects the 5-hour plan limit (agents dying within minutes) and sleeps 20 min.
- **Keep this folder outside `/tmp`**: macOS wipes `/tmp` on reboot, which kills a long run.
- Closed lid: `sudo pmset -a disablesleep 1` (undo with `0`). Everything else is your own browser session.

## Campaigns: one agent, one mission (set up with /campaign)

`supervisor.py` runs broad agents nonstop. A **campaign** is the targeted version: you say what you want and one agent
does exactly that. `campaign.py` builds its prompt from `prompt_template.md` + `rules/` + the channel rule
(`rules/campaign_forms.md`, `rules/founder_email.md`, `rules/linkedin_founders.md`) + a CAMPAIGN SCOPE block (roles,
places, freshness window, sources with their API URLs, effort budget) + the shared ledger + `do_not_contact.txt`.

- Campaign files: `campaigns/<name>.json` (git-ignored, yours). Fields: `tag`, `channel`, `goal` (your words), `roles`,
  `avoid`, `locations`, `max_age_days`, `remote_max_age_days`, `sources`, `companies`, `skip_companies`, `extra_rules`,
  `target_count`, `budget_tool_calls`, `max_per_company`, `salary_answer`, `user_authorized_outreach`, `report_language`,
  `handoff` (true: captchas and logins are handed to you, see below), `handoff_wait_min` (default 15).
- `campaign.py claim <TAG> <company>` is atomic (file lock): it prints `OK` once per company across every agent, run and
  restart, and `TAKEN` afterwards or for anything in `do_not_contact.txt`. `launch.sh` allows the agent exactly three shell
  commands: `tailor.py`, `campaign.py claim` and `campaign.py notify`.
- Hand-off mode (`"handoff": true`): on a login, account or code wall the agent hands the tab to you before filling; on a
  captcha it fills everything, passes the quality gate, and hands you the tab to solve the captcha and click Submit
  (captcha answers expire in about 2 minutes, so the person who solves it submits). `campaign.py notify` shows a desktop
  notification (macOS `osascript`, Linux `notify-send`; page text is passed only as argv) and the agent logs
  `HANDOFF <Company> | <need> | <URL>`. The agent never solves captchas, types passwords or creates accounts.
- `campaign.py status [TAG]` counts `CONFIRMED`, `EMAIL SENT`, `LINKEDIN MSG SENT`, `GATE OK`, `HANDOFF`, `BLOCKED`,
  `SKIPPED`, `NOEMAIL` from `live.log`, lists hand-offs still `WAITING FOR YOU`, warns when done lines outnumber gate lines, and surfaces limit / captcha / warning lines.

## One tailored, ATS-safe CV per application (works for anyone)

Most applicant tracking systems rank on the posting's own words and drop résumés that do not parse. This folder
generates a fresh one-page PDF for **every** posting from YOUR true facts, checks that an ATS can parse it, and
gates every submit on that check.

```bash
pip install -r requirements.txt                 # reportlab + pypdf
cp ../cv_data.example.json ../cv_data.json      # then replace EVERYTHING with your own true facts (git-ignored)
python3 -I cvgen.py                             # base CVs, one per family and language, in output_dir (default ~/job-copilot-cv)
python3 -I ats_check.py ~/job-copilot-cv        # parse check, writes ats_check_report.md, exit 1 on FAIL
python3 -I tailor.py --family sdr_bdr --lang EN --role 'Sales Development Representative' --company 'Acme' \
        --city 'Dublin' --country 'Ireland' --keywords 'outbound,HubSpot,cold calling'
python3 -I tailor.py ... --jd-text "$(cat posting.txt)"   # finds your true skills in the posting text, prints JD COVERAGE
```

- `cv_data.json`: your name, contacts, links, one block per language (`EN`, `FR`, ...), `families` (summary angle per kind of
  role) and `true_skills` (the ONLY keywords the tailor may ever add). Nothing outside it can appear in a CV.
- `cvgen.py`: single column, real selectable text (embedded Carlito/Lato, SIL OFL), clickable links, right-aligned dates,
  A4 or Letter (`page_size`), one-page fit loop. No tables, columns, images or text boxes.
- `tailor.py`: mirrors the posting's exact title and company in the summary, keeps only the posting keywords that are in
  `true_skills` (prints `KEPT` / `DROPPED`), writes the location line (home city, "open to remote work" or "open to
  relocation to <City>, <Country>"), saves under `output_dir/tailored/`, runs the ATS check and prints `ATS CHECK PASS|FAIL`.
- `ats_check.py`: reads the PDF like a parser: extractable text, name first, one e-mail and phone in the header, standard
  section headings in order, a parseable date on every entry, fonts and sizes, links. It is an approximation: nobody outside
  an ATS vendor can see inside the real parser, so a PASS lowers the risk, it does not guarantee a result.
- `rules/ats_tailoring.md` is injected into every agent prompt: tailor per offer, upload only after `ATS CHECK PASS`, and the
  **hard gate** (tailored file uploaded, no empty required field, then `GATE OK | ... ` before submit, `CONFIRMED ...` after).
- `audit.py [hours] [launch]`: read-only audit of the agent transcripts (tailor called? tailored file uploaded? gate lines?
  forbidden terms typed?). Optional `forbidden_terms` and `wrong_city_regex` in `config.json` extend the checks.
  `mark_offsets.py` (called by `run_all.sh`) marks where a launch starts, `stop_after.py N SECONDS` is a bounded test run.
- `cost_report.py [folder] [registry.txt]`: what the agents cost. Sums the `total_cost_usd` and per-model token counters of every
  finished run (no price table, the CLI reports the cost itself), then divides by the number of declared applications (lines of the
  registry file) and by the number of `CONFIRMED` lines, and prints each formula. The total is a floor (runs that were cut off write
  no result), and "declared" is not "submitted": cross-check with the acknowledgment e-mails before quoting a cost per application.
- `latency.py [folder] [--responses responses.csv]`: **how old was the posting when you applied, and how fast did companies answer?**
  The watcher stores each posting's real first-publication time (Ashby `publishedAt`, Greenhouse `first_published`, Lever `createdAt`;
  never Greenhouse `updated_at`, which moves on every edit). The supervisor ages the 24 h cap on that date, logs every hand-off in
  `dispatch.jsonl` and puts `posted=` on each queue line. Agents print `CONFIRMED <company> | <role> | posted=<ISO or unknown> | <url>` and
  `livefilter.py` turns it into a dated line of `applications.jsonl` (the text log only keeps HH:MM:SS). `latency.py` then prints the posting
  age at application in buckets (<6h, 6-12h, 12-24h, 24-48h, 48h+, unknown). With `responses.csv` (header `company,kind,date`, kind =
  `ack|reject|next_step`, filled from your mailbox) it adds rejections, next steps and the median answer time per bucket. Delays count from
  YOUR application, not from the posting. `posted=unknown` is kept as unknown, never guessed; buckets under 10 applications are flagged.
- Keep `output_dir` on a path **without spaces** (browsers' file-upload tools may refuse some folders).
- The same pipeline serves several people: one `cv_data.json` (or `JOB_CV_DATA=/path/to/other.json`) per person.
