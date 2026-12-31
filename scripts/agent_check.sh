#!/bin/bash
# Runs the Mitigation Agent end to end and checks the approval gate (AC-05, AC-13).
# Usage: agent_check.sh [shipment ID or risk level]     e.g. agent_check.sh low
SHIP="${1:-SHP-050353}"
login() { curl -s -X POST http://localhost:8000/auth/login -d "username=$1&password=$2" | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])'; }
A=$(login analyst_user analyst123); L=$(login lead_user lead123)

case "$SHIP" in low|medium|high|critical)
  SHIP=$(curl -s -H "Authorization: Bearer $A" "http://localhost:8000/shipments/at-risk?risk_level=$SHIP&page_size=1" | python3 -c 'import sys,json; print(json.load(sys.stdin)["items"][0]["shipment_id"])');;
esac

echo "== agent run for $SHIP =="
START=$(date +%s)
curl -s -m 900 -X POST -H "Authorization: Bearer $A" "http://localhost:8000/mitigations/$SHIP/recommend" > /tmp/mit.json
echo "took $(( $(date +%s) - START ))s"
python3 - <<'PY'
import json
d = json.load(open("/tmp/mit.json"))
if "detail" in d:
    print("ERROR DETAIL:", d["detail"]); raise SystemExit
print("ACTION   :", d.get("action_type"), "| STATUS:", d.get("status"))
print("RECOMMEND:", d.get("recommendation"))
print("IMPACT   :", d.get("expected_impact"))
print("\nTRACE:")
for t in d.get("tool_trace") or []:
    what = (t.get("tool_calls") or [t.get("purpose")])[0]
    print(f"  step {t['step']}: {t['type']:9} {what}  {t.get('args', '')}  {t.get('selected_by', '')}")
    if t.get("purpose") == "choose_tools": print("            ->", t.get("content", "")[:200])
    for p in t.get("problems") or []: print("            REJECTED:", p)
    for r in t.get("results", []): print("            ->", r["content"][:110])
PY
ID=$(python3 -c 'import json; print(json.load(open("/tmp/mit.json")).get("id",""))')
if [ -n "$ID" ]; then
  echo; echo "== approval gate =="
  echo -n "analyst approve (expect 403): "; curl -s -o /dev/null -w "%{http_code}\n" -X POST -H "Authorization: Bearer $A" -H "Content-Type: application/json" -d '{"approved": true}' "http://localhost:8000/mitigations/$ID/approve"
  echo -n "lead approve    (expect 200): "; curl -s -o /dev/null -w "%{http_code}\n" -X POST -H "Authorization: Bearer $L" -H "Content-Type: application/json" -d '{"approved": true}' "http://localhost:8000/mitigations/$ID/approve"
fi
