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

edit("backend/services/agent_service.py", [
    ("AgentError class", "MAX_STEPS = 10\n",
     "MAX_STEPS = 10\n\n\nclass AgentError(Exception):\n    \"\"\"Raised when the agent cannot produce a recommendation (nothing is saved).\"\"\"\n",
     "class AgentError"),
    ("raise instead of returning fake result",
     '''        return {
            "recommendation": f"Agent error: {e}. Manual review required.",
            "action_type": "escalate",
            "expected_impact": "Unknown",
            "tool_trace": [{"error": str(e)}],
        }''',
     "        raise AgentError(str(e)) from e", "raise AgentError(str(e))"),
])
edit("backend/routers/mitigations.py", [
    ("import AgentError", "    from services.agent_service import run_mitigation_agent\n",
     "    from services.agent_service import AgentError, run_mitigation_agent\n", "import AgentError, run_mitigation_agent"),
    ("return 502 and save nothing on failure",
     "    result = run_mitigation_agent(shipment_id=shipment_id, db=db)\n",
     "    try:\n        result = run_mitigation_agent(shipment_id=shipment_id, db=db)\n"
     "    except AgentError as e:\n"
     "        raise HTTPException(\n"
     "            status_code=status.HTTP_502_BAD_GATEWAY,\n"
     "            detail=f\"Mitigation agent unavailable: {e}\",\n"
     "        )\n",
     "except AgentError"),
])
print("Done.")
