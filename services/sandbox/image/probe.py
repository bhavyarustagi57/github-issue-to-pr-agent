from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

mode = sys.argv[1] if len(sys.argv) == 2 else ""

if mode == "identity":
    identity = json.loads(Path("/workspace/control/identity.json").read_text(encoding="utf-8"))
    canary = Path("/workspace/work/.sandbox-probe")
    canary.write_text("ok", encoding="ascii")
    network_disabled = False
    try:
        with socket.create_connection(("192.0.2.1", 9), timeout=0.2):
            network_disabled = False
    except OSError:
        network_disabled = True
    print(
        json.dumps(
            {
                "identity": identity,
                "environment_names": sorted(os.environ),
                "network_disabled": network_disabled,
                "workspace_writable": canary.read_text(encoding="ascii") == "ok",
            },
            sort_keys=True,
        )
    )
elif mode == "failure":
    print("controlled probe failure", file=sys.stderr)
    raise SystemExit(7)
elif mode == "timeout":
    subprocess.Popen(["python", "-c", "import time; time.sleep(3600)"])
    time.sleep(3600)
elif mode == "output-limit":
    chunk = "x" * 16_384
    while True:
        print(chunk, flush=True)
else:
    raise SystemExit(2)
