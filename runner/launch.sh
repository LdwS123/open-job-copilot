#!/bin/zsh
# usage: launch.sh <promptname> <TAG>      (campaign.py launch <name> calls this for you)
# The agent may only: drive Chrome, build tailored CVs (tailor.py) and claim companies (campaign.py claim).
R="$(cd "$(dirname "$0")" && pwd)"; cd "$R"
CVDIR="${JOB_CV_DIR:-$(python3 -I -c 'import json,os;d=json.load(open("../cv_data.json")) if os.path.exists("../cv_data.json") else {};print(os.path.expanduser(d.get("output_dir") or "~/job-copilot-cv"))' 2>/dev/null)}"
mkdir -p "$CVDIR"
claude --chrome --model "${AGENT_MODEL:-sonnet}" -p "$(cat prompt_$1.txt)" \
  --allowedTools "mcp__claude-in-chrome__*" "Bash(python3 -I tailor.py:*)" "Bash(python3 -I campaign.py claim:*)" "Bash(python3 -I campaign.py notify:*)" \
  --add-dir "$CVDIR" --output-format stream-json --verbose < /dev/null 2>&1 \
  | python3 -I livefilter.py "$R/live.log" "apply_$1_raw.jsonl" "apply_$1_final.out" "[$2]"
