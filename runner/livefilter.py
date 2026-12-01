import sys, json, time, os
os.umask(0o077)  # logs may contain form values typed into applications: owner-only files
DEBUG = bool(os.environ.get('AGENT_DEBUG'))
out = open(sys.argv[1], 'a', buffering=1); raw = open(sys.argv[2], 'a', buffering=1) if DEBUG else None; final = open(sys.argv[3], 'w')
tag = (sys.argv[4] + ' ') if len(sys.argv) > 4 else ''
APPS = os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), 'applications.jsonl')  # one dated record per CONFIRMED line, read by latency.py
def log(s): out.write(time.strftime('%H:%M:%S ') + tag + s + '\n')
def record(text):
    """`CONFIRMED <company> | <role> | posted=<ISO or unknown> | <url>` -> dated JSON line (log.txt only keeps HH:MM:SS, no date)."""
    for ln in text.splitlines():
        if not ln.lstrip().startswith('CONFIRMED '): continue
        parts = [p.strip() for p in ln.lstrip()[len('CONFIRMED '):].split('|')]
        posted = next((p[len('posted='):] for p in parts if p.startswith('posted=')), 'unknown')
        url = next((p for p in parts if p.startswith('https://')), '')
        with open(APPS, 'a') as f:
            f.write(json.dumps({'applied_at': int(time.time()), 'run': tag.strip(), 'company': parts[0][:80],
                                'role': (parts[1] if len(parts) > 1 and not parts[1].startswith(('posted=', 'https://')) else '')[:120],
                                'posted': posted[:40], 'url': url[:300]}) + '\n')
log('--- run started ---')
for line in sys.stdin:
    if raw: raw.write(line)  # raw transcript only with AGENT_DEBUG=1
    try: e = json.loads(line)
    except Exception: continue
    if e.get('type') == 'assistant':
        for c in e.get('message', {}).get('content', []):
            if c.get('type') == 'text' and c['text'].strip():
                for ln in [l for l in c['text'].strip().splitlines() if l.strip()][:60]: log(ln.rstrip()[:400])  # one line each: CONFIRMED / SENT lines stay countable
                record(c['text'])
            elif c.get('type') == 'tool_use':
                i = c.get('input', {}); log('> ' + c.get('name', '').replace('mcp__claude-in-chrome__', '') + ' ' + str(i.get('url') or i.get('action') or i.get('query') or '')[:140])  # never log typed 'text' values
    elif e.get('type') == 'result':
        final.write(e.get('result', '')); final.flush(); log('--- run finished ---')
