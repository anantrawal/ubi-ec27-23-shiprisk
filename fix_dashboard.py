import sys

def edit(path, edits):
    s = open(path).read()
    print(path)
    for label, old, new, marker in edits:
        if marker in s:
            print(f"  already applied: {label}")
        elif s.count(old) != 1:
            sys.exit(f"  FAILED: {label} (expected text not found exactly once). Send me {path}")
        else:
            s = s.replace(old, new)
            print(f"  applied: {label}")
    open(path, "w").write(s)

SUMMARY = '''@router.get("/summary")
def get_risk_summary(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """GET /shipments/summary - in-transit shipment counts per risk level."""
    rows = (
        db.query(RiskScore.risk_level, func.count(RiskScore.id))
        .join(Shipment, Shipment.id == RiskScore.shipment_id)
        .filter(Shipment.is_in_transit.is_(True))
        .group_by(RiskScore.risk_level)
        .all()
    )
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    counts.update({level: n for level, n in rows})
    return {"total": sum(counts.values()), **counts}


'''

edit("backend/routers/shipments.py", [
    ("import func", "from sqlalchemy.orm import Session, joinedload",
     "from sqlalchemy import func\nfrom sqlalchemy.orm import Session, joinedload", "from sqlalchemy import func"),
    ("summary endpoint", '@router.get("/{shipment_id}", response_model=ShipmentDetail)',
     SUMMARY + '@router.get("/{shipment_id}", response_model=ShipmentDetail)', "def get_risk_summary"),
    ("tie-break by soonest arrival", "q = q.order_by(RiskScore.score.desc())",
     "q = q.order_by(RiskScore.score.desc(), Shipment.planned_arrival.asc())", "Shipment.planned_arrival.asc()"),
])
edit("frontend/src/api/client.js", [
    ("getSummary call", "  getAtRisk: (params) => client.get('/shipments/at-risk', { params }),",
     "  getAtRisk: (params) => client.get('/shipments/at-risk', { params }),\n  getSummary: () => client.get('/shipments/summary'),",
     "getSummary"),
])
edit("frontend/src/pages/DashboardPage.jsx", [
    ("summary state", "  const [data, setData] = useState(null)\n",
     "  const [data, setData] = useState(null)\n  const [summary, setSummary] = useState(null)\n", "setSummary] = useState"),
    ("load summary", "  useEffect(() => { fetchData() }, [fetchData])\n",
     "  useEffect(() => { fetchData() }, [fetchData])\n\n  useEffect(() => {\n    api.getSummary().then(({ data: s }) => setSummary(s)).catch(() => {})\n  }, [])\n",
     "api.getSummary()"),
    ("cards use real totals", "  const counts = data?.items?.reduce((acc, s) => {\n    const rl = s.risk_score?.risk_level || 'low'\n    acc[rl] = (acc[rl] || 0) + 1\n    return acc\n  }, {}) || {}\n",
     "  const counts = summary || {}\n", "const counts = summary"),
    ("total card", "value={data?.total ?? '—'}", "value={summary?.total ?? '—'}", "summary?.total"),
])
print("Done.")
