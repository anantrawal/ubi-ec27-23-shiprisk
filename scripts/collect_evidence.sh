#!/bin/bash
# Collects the measured evidence for the runbook: AC-03 (lane reconciliation), AC-06 (dashboard timing), data volumes.
# Usage: ./scripts/collect_evidence.sh           (stack must be running)
#        ./scripts/collect_evidence.sh --agent   also runs the agent on 10 shipments (AC-04, about 2 minutes)
OUT="docs/evidence/evidence_$(date +%Y%m%d_%H%M).txt"
mkdir -p docs/evidence
psql_run() { docker compose exec -T postgres psql -U shiprisk_user -d shiprisk "$@" 2>/dev/null; }

{
echo "ShipRisk evidence collected $(date)"
echo
echo "=== Data volumes ==="
psql_run -c "SELECT 'shipments' AS tbl, COUNT(*) FROM shipments UNION ALL SELECT 'in-transit shipments', COUNT(*) FROM shipments WHERE is_in_transit UNION ALL SELECT 'milestones', COUNT(*) FROM milestones UNION ALL SELECT 'disruptions', COUNT(*) FROM disruptions UNION ALL SELECT 'risk_scores', COUNT(*) FROM risk_scores UNION ALL SELECT 'lane_performance (latest date)', COUNT(*) FROM lane_performance WHERE computed_date=(SELECT MAX(computed_date) FROM lane_performance) UNION ALL SELECT 'data_quality_results', COUNT(*) FROM data_quality_results UNION ALL SELECT 'document_chunks', COUNT(*) FROM document_chunks;"
echo "=== Risk level distribution (in-transit) ==="
psql_run -c "SELECT risk_level, COUNT(*) FROM risk_scores GROUP BY 1 ORDER BY 2 DESC;"
echo "=== AC-03: lane metrics - Gold table vs independent SQL on the raw shipments (diff columns must be 0) ==="
psql_run -c "
WITH hist AS (
  SELECT l.lane_code, l.id AS lane_id, COUNT(*) AS total,
         COUNT(*) FILTER (WHERE s.actual_arrival <= s.planned_arrival + interval '4 hours') AS on_time
  FROM shipments s JOIN lanes l ON l.id = s.lane_id
  WHERE s.is_in_transit = false GROUP BY l.lane_code, l.id)
SELECT h.lane_code, h.total AS sql_total, p.total_shipments AS gold_total,
       h.on_time AS sql_on_time, p.on_time_count AS gold_on_time,
       ROUND(100.0*h.on_time/h.total, 2) AS sql_rate, p.on_time_rate AS gold_rate,
       h.total - p.total_shipments AS diff_total, h.on_time - p.on_time_count AS diff_on_time
FROM hist h JOIN lane_performance p ON p.lane_id = h.lane_id
WHERE p.computed_date = (SELECT MAX(computed_date) FROM lane_performance)
ORDER BY h.lane_code;"
echo "=== AC-06: API response time in seconds (5 calls each) ==="
TOKEN=$(curl -s -X POST http://localhost:8000/auth/login -d 'username=analyst_user&password=analyst123' | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')
for path in "/shipments/at-risk?page_size=20" "/shipments/at-risk?risk_level=critical&page_size=20" "/shipments/summary" "/lanes/SHG-LAX-SEA/performance"; do
  echo "GET $path"
  for i in 1 2 3 4 5; do curl -s -o /dev/null -H "Authorization: Bearer $TOKEN" -w "  %{time_total}s (HTTP %{http_code})\n" "http://localhost:8000$path"; done
done
echo "=== AC-11: authentication checks ==="
echo -n "no token on /shipments/at-risk -> "; curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/shipments/at-risk
echo -n "analyst on approve endpoint   -> "; curl -s -o /dev/null -w "%{http_code}\n" -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"approved":true}' http://localhost:8000/mitigations/999999/approve
echo "=== AC-10: OpenAPI paths served at /docs ==="
curl -s http://localhost:8000/openapi.json | python3 -c 'import sys,json; d=json.load(sys.stdin); [print(f"  {m.upper():6} {p}") for p,v in sorted(d["paths"].items()) for m in v]'
if [ "$1" = "--agent" ]; then
  echo "=== AC-04: 10 agent runs, each recommendation must cite the playbook ==="
  TOKEN="$TOKEN" python3 - <<'PY'
import json, os, time, urllib.request
BASE, HEAD = "http://localhost:8000", {"Authorization": "Bearer " + os.environ["TOKEN"]}
def call(path, method="GET"):
    req = urllib.request.Request(BASE + path, method=method, headers=HEAD)
    return json.load(urllib.request.urlopen(req, timeout=600))
cited, times, corrected, fallback = 0, [], 0, 0
for s in call("/shipments/at-risk?page_size=10")["items"]:
    started = time.time()
    try:
        m = call(f"/mitigations/{s['shipment_id']}/recommend", "POST")
        ok = "mitigation_playbook" in m["recommendation"].split("Sources: ")[-1] and "Sources: " in m["recommendation"]
        note = m["action_type"]
        retried = any(t.get("purpose") == "correct_draft" for t in m["tool_trace"])
        ruled = "Rule-based fallback" in m["recommendation"]
        corrected += retried and not ruled
        fallback += ruled
        note += "  (rule-based)" if ruled else "  (corrected)" if retried else ""
    except Exception as e:
        ok, note = False, f"ERROR {e}"
    cited += ok
    times.append(time.time() - started)
    print(f"  {s['shipment_id']}  {'cited' if ok else 'NOT CITED'}  {note}  {times[-1]:.1f}s")
print(f"cited: {cited}/{len(times)}   average time: {sum(times) / len(times):.1f}s   corrected: {corrected}   rule-based: {fallback}")
PY
fi
echo "=== Containers ==="
docker compose ps --format "table {{.Service}}\t{{.Status}}"
} 2>&1 | tee "$OUT"
echo; echo "Saved: $OUT"
