# ShipRisk Mitigation Playbook v2.1
## Control Tower Standard Operating Procedures

### 1. Port Congestion

**Trigger:** Active port congestion disruption with severity ≥ 3, or shipment delayed at port > 2 days.

**Recommended Actions (in priority order):**
1. **Re-route** via an alternate port if available and delay > 3 days. Preferred alternates: Chennai for Mumbai, Ningbo for Shanghai, Felixstowe for Rotterdam.
2. **Notify customer** immediately if ETA revision exceeds 48 hours.
3. **Escalate** to senior operations manager if re-route cost exceeds $10,000 or if the customer SLA breach penalty exceeds $5,000.

**Expected Impact:** Re-routing during port congestion above 3 days reduces average additional delay by 1.8 days.

---

### 2. Weather Disruption

**Trigger:** Active weather event (tropical storm, blizzard) on the lane route with severity ≥ 2.

**Recommended Actions:**
1. **Monitor** for 24 hours if severity ≤ 2 and ETA impact is < 1 day.
2. **Notify customer** proactively if severity ≥ 3 or ETA impact is ≥ 1 day.
3. **Re-route** only if weather is expected to persist > 5 days (use carrier's alternate routing).

**Customer Notification Threshold:** Notify within 4 hours of identifying a weather disruption that will delay delivery by more than 24 hours.

---

### 3. Strike Action

**Trigger:** Active strike at origin or destination port/hub.

**Recommended Actions:**
1. **Escalate** to customer account manager immediately — strikes are unpredictable in duration.
2. **Notify customer** within 2 hours of strike confirmation.
3. **Re-route** via alternate carrier if strike expected to last > 48 hours.

---

### 4. Customs Delay

**Trigger:** Shipment held at customs > 48 hours beyond planned clearance time.

**Recommended Actions:**
1. **Notify customer** of customs hold within 24 hours.
2. Contact carrier's customs broker to expedite.
3. **Escalate** if customs hold > 5 days.

---

### 5. Risk Score Thresholds

| Risk Level | Score | Required Action |
|---|---|---|
| Low | 0–24 | Monitor only |
| Medium | 25–49 | Notify team lead |
| High | 50–74 | Notify customer + recommend mitigation |
| Critical | 75–100 | Immediate action + lead approval required |

All actions for High and Critical shipments require documentation in the audit log.

---

### 6. Escalation Matrix

| Situation | Escalate To | Within |
|---|---|---|
| Re-route cost > $10,000 | Senior Operations Manager | 2 hours |
| Customer SLA breach > $5,000 penalty | Account Manager + Finance | 1 hour |
| Strike duration unknown | Customer Account Manager | Immediately |
| Customs hold > 5 days | Trade Compliance Team | Same day |
