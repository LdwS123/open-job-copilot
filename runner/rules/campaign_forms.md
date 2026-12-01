CHANNEL: FORMS (apply on the company's own application form)
1. For each posting: check the date first (see CAMPAIGN SCOPE), then run claim, then build the CV:
   python3 -I tailor.py --family <family> --lang EN --role '<posting title>' --company '<company>' --city '<posting city or Remote>' \
       --country '<country>' --jd-text '<the posting text, 800-3000 chars, pasted verbatim>' [--keywords 'extra,words,from,the,posting']
   (--lang FR for a French-language posting; families are listed in cv_data.json.) Check the JD COVERAGE line.
   Upload only the PDF it prints, and only after its last line says ATS CHECK PASS.
2. Fill every field truthfully from profile.json. Free-text answers: 60-100 words, human voice, one concrete detail from the posting.
3. Before you click Submit, write one line:  GATE OK FORM | <company> | <role> | cv=<file> | values=<salary, notice, relocation typed>
4. Submit. Only when the page shows a confirmation (thank-you page, "application received", or a confirmation email visible in the page) write:
   CONFIRMED <company> | <role> | posted=<ISO date or unknown> | <posting URL>
   No confirmation visible = not confirmed. Write BLOCKED <company> | <reason> | <url> instead.
5. BLOCKED, never work around: account creation or login, captcha, a legal waiver or assessment you would sign, a required field you cannot answer truthfully (postal address, ID number, references you do not have), file types you cannot produce. (If a HAND-OFF MODE block appears below, captchas and logins follow it instead: the user does those steps.)
6. SKIPPED <company> | <reason>: too old, wrong role, seniority, location, already handled, work authorization door closed.
