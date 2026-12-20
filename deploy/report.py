#!/usr/bin/env python3
"""Pushes a health report to the `health` branch of the GitHub repo, so Claude can see
how the server is doing and read errors without anyone copying logs.
Secrets (tokens, keys) are scrubbed before anything leaves the server."""
import base64
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent
STATE = DIR / "deploy" / ".state"
CRED = Path.home() / ".config" / "cs-market-bot" / "git-credentials"


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, cwd=DIR, capture_output=True, text=True, timeout=60).stdout
    except Exception as e:  # noqa
        return f"<{e}>"


def scrub(text):
    text = re.sub(r"bot\d+:[A-Za-z0-9_-]{20,}", "bot<telegram-token>", text)
    text = re.sub(r"(gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}", "<github-token>", text)
    text = re.sub(r"(?i)(authorization|api[_-]?key|token|secret|password)([\"':= ]+)[^\s\"',}]{8,}", r"\1\2<hidden>", text)
    text = re.sub(r"https://[^@\s]+@github\.com", "https://<credentials>@github.com", text)
    return text


def token_and_repo():
    line = CRED.read_text().strip().splitlines()[0]          # https://user:TOKEN@github.com
    tok = line.split(":", 2)[2].split("@")[0]
    url = sh("git remote get-url origin").strip()
    repo = re.sub(r"^https://(.*@)?github\.com/|\.git$", "", url)
    return tok, repo


def get_json(url, timeout=8):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.load(r)
    except Exception as e:  # noqa
        return {"error": str(e)}


def main():
    event = sys.argv[1] if len(sys.argv) > 1 else "ok"
    report = {
        "time": time.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "event": event,
        "commit": sh("git log -1 --format='%h %s (%ci)'").strip(),
        "bad_commit": (STATE / "bad_commit").read_text().strip() if (STATE / "bad_commit").exists() else None,
        "container": sh("docker inspect -f '{{.State.Status}} health={{if .State.Health}}{{.State.Health.Status}}{{end}} restarts={{.RestartCount}} started={{.State.StartedAt}}' cs-market-bot").strip(),
        "sources": get_json("http://127.0.0.1:8080/api/status"),
        "summary": get_json("http://127.0.0.1:8080/api/summary"),
        "images": get_json("http://127.0.0.1:8080/api/images"),
        "disk": sh("df -h --output=size,used,avail,pcent / | tail -1").strip(),
        "data_size": sh("du -sh data 2>/dev/null | cut -f1").strip(),
        "memory": sh("free -m | awk '/Mem:/{print $3\" MB used of \"$2\" MB\"}'").strip(),
        "uptime": sh("uptime -p").strip(),
    }
    text = "# Server health report\n\n```json\n" + json.dumps(report, indent=2, default=str) + "\n```\n"
    text += "\n## Bot log (last 150 lines)\n\n```\n" + sh("docker compose logs --no-color --tail 150 2>&1") + "\n```\n"
    text += "\n## Updater log (last 60 lines)\n\n```\n" + sh(f"tail -n 60 {STATE / 'update.log'} 2>/dev/null") + "\n```\n"
    if (STATE / "failed_version.log").exists():
        text += "\n## Log of the last version that failed and was rolled back\n\n```\n" + \
                (STATE / "failed_version.log").read_text()[-12000:] + "\n```\n"
    text = scrub(text)

    tok, repo = token_and_repo()
    api = f"https://api.github.com/repos/{repo}/contents/HEALTH.md"
    hdr = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "User-Agent": "cs-market-bot"}
    sha = None
    try:
        req = urllib.request.Request(api + "?ref=health", headers=hdr)
        with urllib.request.urlopen(req, timeout=15) as r:
            sha = json.load(r).get("sha")
    except urllib.error.HTTPError as e:
        if e.code == 404:                                   # create the health branch from main
            req = urllib.request.Request(f"https://api.github.com/repos/{repo}/git/ref/heads/main", headers=hdr)
            with urllib.request.urlopen(req, timeout=15) as r:
                main_sha = json.load(r)["object"]["sha"]
            body = json.dumps({"ref": "refs/heads/health", "sha": main_sha}).encode()
            try:
                urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{repo}/git/refs",
                                                              data=body, headers=hdr, method="POST"), timeout=15)
            except urllib.error.HTTPError:
                pass
    body = {"message": f"health: {event}", "branch": "health",
            "content": base64.b64encode(text.encode()).decode()}
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(api, data=json.dumps(body).encode(), headers=hdr, method="PUT")
    urllib.request.urlopen(req, timeout=20)
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "last_report").write_text(str(int(time.time())))


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as e:
        hint = {401: "token is wrong or expired – make a new one",
                403: "token needs Contents: Read and write on cs-market-bot",
                404: "token has no access to the cs-market-bot repository"}.get(e.code, e.reason)
        msg = f"health report not sent: GitHub said {e.code} ({hint})"
        print(msg)
        STATE.mkdir(parents=True, exist_ok=True)
        with open(STATE / "update.log", "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except Exception as e:  # noqa
        print(f"health report not sent: {e}")
