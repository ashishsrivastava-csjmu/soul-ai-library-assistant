"""Supervisor started by the "CSJMU Library AI Assistant" scheduled task: runs the HTTP server and, when a
certificate exists, the HTTPS server as well; both log to logs/service.log. If either stops, both are stopped
and the task's restart setting brings them back."""
import os, subprocess, sys, time, datetime, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
os.chdir(ROOT)
PY = ROOT / "venv" / "Scripts" / "python.exe"
if not PY.exists():
    PY = pathlib.Path(sys.executable)
hp, sp = 8000, 8443
try:
    parts = (ROOT / "ports.txt").read_text().split()
    hp, sp = int(parts[0]), int(parts[1])
except Exception:
    pass
logs = ROOT / "logs"; logs.mkdir(exist_ok=True)
logf = logs / "service.log"
if logf.exists() and logf.stat().st_size > 20_000_000:
    logf.replace(logs / "service.old.log")
log = open(logf, "a", encoding="utf-8", errors="replace")
def say(msg): log.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n"); log.flush()

env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
cmds = [[str(PY), "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", str(hp)]]
if (ROOT / "certs" / "server.crt").exists() and (ROOT / "certs" / "server.key").exists():
    cmds.append([str(PY), "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", str(sp),
                 "--ssl-keyfile", str(ROOT / "certs" / "server.key"), "--ssl-certfile", str(ROOT / "certs" / "server.crt")])
else:
    say("no certs/server.crt - HTTPS not started (run Install.bat again or tools\\make_cert.py)")
say(f"starting: http {hp}" + (f", https {sp}" if len(cmds) == 2 else ""))
procs = [subprocess.Popen(c, stdout=log, stderr=subprocess.STDOUT, env=env, cwd=str(ROOT)) for c in cmds]
try:
    while True:
        for p in procs:
            if p.poll() is not None:
                say(f"server on port {p.args[7]} stopped with code {p.returncode} - stopping the other and exiting for restart")
                for q in procs:
                    if q.poll() is None:
                        q.terminate()
                sys.exit(1)
        time.sleep(3)
except KeyboardInterrupt:
    for q in procs:
        if q.poll() is None:
            q.terminate()
