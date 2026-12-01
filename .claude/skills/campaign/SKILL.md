---
name: campaign
description: Set up and launch a targeted job-application campaign (which jobs, where, how fresh, which channel) for open-job-copilot, then follow its results. Use when the user says what jobs they want to apply for, asks to "apply to X in Y", "launch an agent for...", "email founders", or "/campaign".
---

A campaign = one agent with one clear mission. You interview the user, write `runner/campaigns/<name>.json`, build it, show what it will do, and launch it only after a yes.

## 0. Check the basics (once)
- `profile.json` and `cv_data.json` exist at the repo root. If not, run the `onboard` skill first: nothing works without a truthful profile and CV data.
- `claude` CLI on PATH and Chrome with the Claude in Chrome extension connected (the agent applies through the user's own Chrome).
- `python3 -I runner/campaign.py list` shows existing campaigns and the examples in `runner/campaigns/examples/`.

## 1. Interview (short, in the user's language, 2-3 questions at a time)
1. **What jobs?** Titles in their words (e.g. "SDR at fintechs", "customer success", "founder's associate"). Anything to avoid (senior, internships, a sector, a company)?
2. **Where?** Cities / countries / remote. Remind them that work-authorization answers always come from `profile.json`, whatever the place.
3. **How fresh?** Default: postings under 2 days, remote ones up to 30 days. Wider (7-30 days) for small markets or niche roles.
4. **Which channel?**
   - `forms` (default): apply on the company's own form. Safest.
   - `founder_email`: the agent emails founders / hiring leads from the webmail already signed in in Chrome, with a tailored CV.
   - `linkedin_founders`: the agent messages founders who are ALREADY their 1st-degree connections and are hiring.
   For the two outreach channels, say plainly: "the agent will send messages in your name, one per person, no follow-ups. OK?" Set `"user_authorized_outreach": true` only on a clear yes in this conversation.
   **Hand-off mode** (`forms` only): for banks, insurers, big corporates and anything on Workday, Taleo, Oracle or SuccessFactors, which usually need a login or a captcha. Explain: "the agent fills everything and sends you a notification; you solve the captcha and click Submit, or sign in / create your account, in the open Chrome tab; it never does those steps itself. You need to stay near the computer." On a yes set `"handoff": true` (and `handoff_wait_min`, default 15). Start from the `finance-handoff` example.
5. **Where to look?** Suggest sources from the role and place (see the keys in `runner/campaign.py` SOURCES: `boards_json`, `ashby`, `greenhouse`, `lever`, `workable`, `recruitee`, `teamtailor`, `smartrecruiters`, `welcometothejungle`, `remote_boards`, `yc`, `company_careers`, `linkedin_connections`). Any dream companies to try first (`companies`)? Any to skip (`skip_companies`)?
6. **How many?** `target_count` (default 15) and the salary answer if it differs from `profile.json` (`salary_answer`).

Never fill a field with a guess. If they say "anything", use the defaults and tell them which.

## 2. Write and build
- Name: short, lowercase, e.g. `fintech-dublin`. Tag: 1-8 capitals/digits, unique among their campaigns, e.g. `FINDUB`.
- Write `runner/campaigns/<name>.json` (start from the closest example). Put the user's own sentence in `goal`.
- Run `python3 -I runner/campaign.py build <name>`. Fix anything it reports. Show the user the summary lines it prints (roles, places, freshness, sources, target, ledger size) in two or three sentences.

## 3. Launch on a yes
- `python3 -I runner/campaign.py launch <name>` (runs in the background; uses the `sonnet` model unless `AGENT_MODEL` is set).
- More than 2-3 agents at once all draw on the same Claude plan limit: say so if they ask for many.
- Several campaigns may run in parallel: `campaign.py claim` guarantees one company is handled by one agent only, and `runner/do_not_contact.txt` (one company per line) is never contacted by any of them.

## 4. Follow the results
- Live: `tail -f runner/live.log | grep -E "CONFIRMED|SENT|BLOCKED|NOEMAIL|HANDOFF|limit|captcha"` (or a Monitor on that command). In hand-off mode, tell the user at once about each `HANDOFF` line: which company, what to do, which tab. Never do that step for them.
- Counts: `python3 -I runner/campaign.py status <TAG>`. Count as done only `CONFIRMED` (forms) and `EMAIL SENT` / `LINKEDIN MSG SENT` lines that follow a `GATE OK` line. Report blocked and skipped too, with reasons. Never round up.
- The agent's final report is in `runner/apply_<name>_final.out` when it ends (`--- campaign done ---`).
- If the log shows a usage limit, captcha or LinkedIn warning, tell the user at once; do not relaunch blindly.

## Hard rules (repeat them to the agent only through the campaign file, never weaken them)
No account creation or login on the user's behalf, no captcha solving (hand-off mode gives those steps to the user, it never automates them), no invented facts on the CV or in answers, truthful work authorization, never answer replies to applications for the user, one application or message per company.
