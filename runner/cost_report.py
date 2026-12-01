#!/usr/bin/env python3 -I
"""Token and cost report for the apply agents. Read-only, no network, no personal data.

usage: python3 -I cost_report.py [folder=.] [registry.txt]

What it does
  1. Reads every apply_s*_raw.jsonl in the folder (the agents' stream-json logs).
  2. Takes each `"type":"result"` event once (deduplicated by session id) and sums
     - total_cost_usd  (the cost the CLI itself reports, so no price table is needed)
     - tokens per model from modelUsage: input, output, cache read, cache write
  3. Counts applications two ways and divides the cost by each:
     - declared:  one per line of the optional registry file (one company per line)
     - confirmed: lines that start with "CONFIRMED " in the agents' text output
  4. Prints the formula next to every number so the result can be checked by hand.

Limits (printed again in the output)
  - A run that was cut off (killed, crashed) never writes a result event: its cost is missing,
    so the total is a floor, not an exact figure.
  - "declared" is what the agents wrote down, not proof the form was submitted.
    Cross-check it with the acknowledgment e-mails before quoting cost per application.
  - The cost of your own interactive Claude sessions is not in these logs.
"""
import glob, json, os, re, sys

folder = sys.argv[1] if len(sys.argv) > 1 else '.'
registry = sys.argv[2] if len(sys.argv) > 2 else None

seen = set()
runs = 0
cost = 0.0
tok = {}          # model -> dict of token counters
confirmed = 0
files = sorted(glob.glob(os.path.join(folder, 'apply_s*_raw.jsonl')))

for path in files:
    with open(path, 'rb') as fh:
        for line in fh.read().decode('utf-8', 'replace').split('\n'):
            if '"type":"result"' not in line and 'CONFIRMED' not in line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get('type') == 'result':
                sid = d.get('session_id')
                if sid in seen:
                    continue
                seen.add(sid)
                runs += 1
                cost += float(d.get('total_cost_usd') or 0)
                for model, u in (d.get('modelUsage') or {}).items():
                    t = tok.setdefault(model, dict(inp=0, out=0, cache_read=0, cache_write=0, usd=0.0))
                    t['inp'] += u.get('inputTokens', 0)
                    t['out'] += u.get('outputTokens', 0)
                    t['cache_read'] += u.get('cacheReadInputTokens', 0)
                    t['cache_write'] += u.get('cacheCreationInputTokens', 0)
                    t['usd'] += u.get('costUSD', 0.0)
            else:
                m = d.get('message')
                c = m.get('content') if isinstance(m, dict) else None
                if isinstance(c, list):
                    for b in c:
                        if isinstance(b, dict) and b.get('type') == 'text':
                            confirmed += len(re.findall(r'^\s*CONFIRMED ', b.get('text', ''), re.M))

declared = 0
if registry and os.path.exists(registry):
    declared = len({l.strip().lower() for l in open(registry, errors='replace') if l.strip()})

total_tokens = sum(t['inp'] + t['out'] + t['cache_read'] + t['cache_write'] for t in tok.values())
print('Files read: %d | finished runs (result events): %d' % (len(files), runs))
print()
print('%-22s %14s %12s %16s %14s %10s' % ('model', 'input', 'output', 'cache read', 'cache write', 'USD'))
for model, t in sorted(tok.items()):
    print('%-22s %14d %12d %16d %14d %10.2f' % (model, t['inp'], t['out'], t['cache_read'], t['cache_write'], t['usd']))
print()
print('Total tokens = input + output + cache read + cache write = %d (%.1f M)' % (total_tokens, total_tokens / 1e6))
print('Total cost   = sum of total_cost_usd over %d result events = %.2f USD (floor: cut-off runs are missing)' % (runs, cost))
print()
for label, n in (('declared (registry lines)', declared), ('confirmed (CONFIRMED lines)', confirmed)):
    if n:
        print('Cost per application, %-28s: %.2f USD / %d = %.2f USD' % (label, cost, n, cost / n))
    else:
        print('Cost per application, %-28s: n/a (count is 0)' % label)
print()
print('Reminder: a declared application is not a proven one; verify with the acknowledgment e-mails.')
