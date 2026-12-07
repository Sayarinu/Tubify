"""Measure the provider helpers that stay alive during steady playback, offline and without an account.

Each helper runs the real provider worker with a synthetic session in place of the keyring, and every
request goes to a closed local proxy, so nothing reaches the network. All helpers stay alive while
they are sampled, so shared pages are split between them as they are in the app.

    python native/tests/measure_helpers.py --output out.json \\
        --helper click=warmup --helper prefetch=warmup,account_history --helper account=catalog
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

SOURCE = Path(__file__).resolve().parents[1] / "src"
DEAD_PROXY = "http://127.0.0.1:9"
BOOTSTRAP = """
import sys, time
sys.path.insert(0, sys.argv[1])
from tubify.account import auth
from tubify.account.session import from_headers

def restore(self):
    self.session = from_headers({"cookie": "SAPISID=synthetic; __Secure-3PAPISID=synthetic", "user-agent": "Mozilla/5.0",
                                 "x-goog-authuser": "0", "x-goog-visitor-id": "synthetic"})
    self.session.captured = time.time()
    self.profile, self.client = {}, None
    return {"connected": True, "profile": {}, "captured": self.session.captured}

auth.AuthService.restore = restore
from tubify.worker import main
main()
"""


def payload(operation, data_dir):
    cache = str(Path(data_dir) / "metadata.sqlite3")
    return {
        "warmup": {"data_dir": data_dir},
        "account_warmup": {},
        "account_history": {"videoId": "aaaaaaaaaaa", "cache_path": cache},
        "catalog": {"cache_path": cache, "route": "home", "params": {}},
        "downloads_status": {"data_dir": data_dir},
    }.get(operation, {})


def pss_mib(pid):
    text = Path(f"/proc/{pid}/smaps_rollup").read_text()
    return round(sum(int(line.split()[1]) for line in text.splitlines() if line.startswith("Pss:")) / 1024, 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--helper", action="append", required=True, help="name=operation[,operation...]")
    parser.add_argument("--settle", type=float, default=3.)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("PSS is read from /proc, so this runs on Linux only.")
    environment = {**os.environ, "HTTP_PROXY": DEAD_PROXY, "HTTPS_PROXY": DEAD_PROXY, "ALL_PROXY": DEAD_PROXY,
                   "http_proxy": DEAD_PROXY, "https_proxy": DEAD_PROXY, "all_proxy": DEAD_PROXY, "NO_PROXY": "", "no_proxy": ""}
    with tempfile.TemporaryDirectory() as data_dir:
        helpers = []
        try:
            for spec in args.helper:
                name, _, operations = spec.partition("=")
                process = subprocess.Popen([sys.executable, "-c", BOOTSTRAP, str(SOURCE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=subprocess.DEVNULL, env=environment, text=True)
                replies = []
                for identifier, operation in enumerate(filter(None, operations.split(",")), 1):
                    started = time.monotonic()
                    process.stdin.write(json.dumps({"id": identifier, "operation": operation, "payload": payload(operation, data_dir)}) + "\n")
                    process.stdin.flush()
                    reply = json.loads(process.stdout.readline())
                    replies.append({"operation": operation, "ok": bool(reply.get("ok")), "code": (reply.get("error") or {}).get("code", ""),
                                    "ms": round((time.monotonic() - started) * 1000, 1)})
                helpers.append((name, process, replies))
            time.sleep(args.settle)
            rows = [{"helper": name, "pss_mib": pss_mib(process.pid), "requests": replies} for name, process, replies in helpers]
        finally:
            for _, process, _ in helpers:
                process.stdin.close()
                process.wait(timeout=10)
    report = {"helpers": rows, "total_pss_mib": round(sum(row["pss_mib"] for row in rows), 3)}
    if args.output:
        args.output.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
