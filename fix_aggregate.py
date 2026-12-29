import sys
path = "pipelines/gold/aggregate.py"
s = open(path).read()

edits = [
    ("severity factor in score",
     "        return min(round(lane_risk + disruption_risk + departure_risk, 2), 100.0)",
     '        sev = active_dis[active_dis["location"].isin([origin_city, dest_city])]["severity"]\n'
     '        severity_risk = (float(sev.max()) / 5.0 * 10.0) if len(sev) else 0.0\n'
     '        return min(round(lane_risk + disruption_risk + departure_risk + severity_risk, 2), 100.0)',
     "severity_risk"),
    ("full shipment upsert",
     "ON CONFLICT (shipment_id) DO UPDATE SET\n                status=EXCLUDED.status, actual_arrival=EXCLUDED.actual_arrival",
     "ON CONFLICT (shipment_id) DO UPDATE SET\n"
     "                lane_id=EXCLUDED.lane_id, carrier=EXCLUDED.carrier, mode=EXCLUDED.mode,\n"
     "                status=EXCLUDED.status, planned_departure=EXCLUDED.planned_departure,\n"
     "                actual_departure=EXCLUDED.actual_departure,\n"
     "                planned_arrival=EXCLUDED.planned_arrival,\n"
     "                actual_arrival=EXCLUDED.actual_arrival,\n"
     "                is_in_transit=EXCLUDED.is_in_transit, cargo_type=EXCLUDED.cargo_type,\n"
     "                customer_id=EXCLUDED.customer_id",
     "lane_id=EXCLUDED.lane_id"),
    ("full disruption upsert",
     "ON CONFLICT (disruption_id) DO UPDATE SET\n                    end_date=EXCLUDED.end_date, severity=EXCLUDED.severity",
     "ON CONFLICT (disruption_id) DO UPDATE SET\n"
     "                    disruption_type=EXCLUDED.disruption_type, location=EXCLUDED.location,\n"
     "                    start_date=EXCLUDED.start_date, end_date=EXCLUDED.end_date,\n"
     "                    severity=EXCLUDED.severity, description=EXCLUDED.description",
     "disruption_type=EXCLUDED"),
    ("clear milestones before reload",
     "        milestone_rows = []\n",
     '        cur.execute("DELETE FROM milestones")  # idempotent reload\n        milestone_rows = []\n',
     "DELETE FROM milestones"),
]
for label, old, new, marker in edits:
    if marker in s:
        print(f"already applied: {label}")
    elif old not in s:
        sys.exit(f"FAILED: {label} - text not found. Send me pipelines/gold/aggregate.py")
    else:
        s = s.replace(old, new)
        print(f"applied: {label}")
open(path, "w").write(s)
print("Done.")
