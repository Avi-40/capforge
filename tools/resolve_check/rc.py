"""Call the running "CapForge 0 - Connect":  python tools/resolve_check/rc.py <action> '<json data>'
Retries, because the CapForge window pings Connect every 6 s through the same request file."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from capforge import resolve_link as rl  # noqa: E402

action = sys.argv[1]
data = json.loads(sys.argv[2]) if len(sys.argv) > 2 else None
for attempt in range(4):
    try:
        print(json.dumps(rl.bridge_call(action, data, timeout=60), indent=1))
        break
    except rl.LinkError as e:
        print("retry:", e, file=sys.stderr)
        time.sleep(1)
