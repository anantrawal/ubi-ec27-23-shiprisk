import sys
path = "docker-compose.yml"
s = open(path).read()
edits = [
    ("backend reads Ollama URL from .env (default: the Docker ollama service)",
     "      OLLAMA_BASE_URL: http://ollama:11434\n",
     "      OLLAMA_BASE_URL: ${OLLAMA_BASE_URL:-http://ollama:11434}\n",
     "OLLAMA_BASE_URL: ${OLLAMA_BASE_URL"),
    ("Docker ollama on host port 11435 (frees 11434 for native Ollama)",
     '      - "11434:11434"\n', '      - "11435:11434"\n', '"11435:11434"'),
    ("pipeline only runs on demand",
     "    container_name: shiprisk_pipeline\n",
     "    container_name: shiprisk_pipeline\n    profiles: [\"tools\"]   # run on demand: docker compose run --rm pipeline\n",
     'profiles: ["tools"]'),
]
for label, old, new, marker in edits:
    if marker in s: print(f"already applied: {label}")
    elif s.count(old) != 1: sys.exit(f"FAILED: {label}. Send me docker-compose.yml")
    else: s = s.replace(old, new); print(f"applied: {label}")
open(path, "w").write(s)
print("Done.")
