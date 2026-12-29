import sys
path = "backend/services/rag_service.py"
s = open(path).read()
edits = [
    ("longer timeout, keep model loaded, cap answer length",
     '        json={"model": settings.OLLAMA_LLM_MODEL, "prompt": prompt, "stream": False},\n        timeout=120,',
     '        json={\n            "model": settings.OLLAMA_LLM_MODEL,\n            "prompt": prompt,\n            "stream": False,\n'
     '            "keep_alive": "30m",\n            "options": {"num_predict": 350, "temperature": 0.2},\n        },\n        timeout=600,',
     '"keep_alive": "30m"'),
    ("smaller prompt (top 4 chunks)", "chunks = _retrieve(question)", "chunks = _retrieve(question, top_k=4)", "top_k=4"),
]
for label, old, new, marker in edits:
    if marker in s: print(f"already applied: {label}")
    elif s.count(old) != 1: sys.exit(f"FAILED: {label}. Send me {path}")
    else: s = s.replace(old, new); print(f"applied: {label}")
open(path, "w").write(s)
print("Done.")
