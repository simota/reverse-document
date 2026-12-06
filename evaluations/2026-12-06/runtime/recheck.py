#!/usr/bin/env python3
"""Repeat bounded capability probes without changing auth/config or permissions."""
import json
import re
import subprocess
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PROBES = {
    "codex_version": ["codex", "--version"],
    "bwrap_readonly": [
        "bwrap", "--ro-bind", "/", "/", "--unshare-user", "--unshare-pid",
        "--proc", "/proc", "--dev", "/dev", "/usr/bin/true",
    ],
    "unshare_user": ["unshare", "-Ur", "/usr/bin/true"],
    "codex_smoke": [
        "codex", "-a", "never", "exec", "--ephemeral", "--skip-git-repo-check",
        "--sandbox", "read-only", "--json",
        "Return exactly smoke-ok. Do not use tools or read or modify files.",
    ],
}


def redact(text):
    return re.sub(r"(Bearer\s+|sk-)[A-Za-z0-9_.-]+", r"\1[REDACTED]", text or "")


def run(command, timeout):
    start = time.monotonic()
    try:
        result = subprocess.run(
            command, cwd=ROOT, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=timeout,
        )
        return {
            "command": command, "returncode": result.returncode,
            "seconds": round(time.monotonic() - start, 3),
            "stdout": redact(result.stdout), "stderr": redact(result.stderr),
        }
    except subprocess.TimeoutExpired:
        return {"command": command, "timeout": timeout,
                "seconds": round(time.monotonic() - start, 3)}


if __name__ == "__main__":
    results = {name: run(command, 35 if name == "codex_smoke" else 15)
               for name, command in PROBES.items()}
    login = subprocess.run(
        ["codex", "login", "status"], cwd=ROOT, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=15,
    )
    login_text = login.stdout + login.stderr
    results["codex_login_status"] = {
        "returncode": login.returncode,
        "logged_in": "Logged in" in login_text,
        "not_logged_in": "Not logged in" in login_text,
        "raw_output_saved": False,
    }
    print(json.dumps(results, ensure_ascii=False, indent=2))
