"""Supervise the add-on's private browser, display and HTTP service."""
import os
import fcntl
from pathlib import Path
import signal
import subprocess
import time
import sys

os.umask(0o077)
os.environ["DISPLAY"] = ":99"
profile = Path("/data/browser")
profile.mkdir(parents=True, exist_ok=True, mode=0o700)
profile_lock = open("/data/.browser-lock", "a")
try:
    fcntl.flock(profile_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit("Il profilo Casa Samsung è già usato da un’altra istanza.")
# Chromium records the container hostname in these locks. A recreated container
# has a different hostname. The volume lock above guarantees exclusive use.
for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
    path = profile / name
    if path.is_symlink() or path.is_file():
        path.unlink()
commands = [
    ["Xvfb", ":99", "-screen", "0", "1280x900x24", "-nolisten", "tcp"],
    ["openbox", "--sm-disable"],
    ["x11vnc", "-display", ":99", "-localhost", "-nopw", "-forever", "-shared", "-rfbport", "5900"],
    ["websockify", "127.0.0.1:6080", "localhost:5900"],
    ["chromium", "--no-sandbox", "--disable-dev-shm-usage", "--no-first-run", "--no-default-browser-check",
     "--disable-session-crashed-bubble", "--password-store=basic", "--remote-debugging-address=127.0.0.1",
     "--remote-debugging-port=9222", "--user-data-dir=/data/browser", "--app=about:blank", "--window-size=1280,900"],
    ["python", "/app/server.py"],
]
processes = []
stopping = False


def stop(signum=None, frame=None):
    global stopping
    stopping = True


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
try:
    for command in commands:
        processes.append(subprocess.Popen(command, stdout=subprocess.DEVNULL if command[0] != "python" else None,
                                          stderr=subprocess.DEVNULL if command[0] != "python" else None))
        time.sleep(0.5)
    while not stopping and all(process.poll() is None for process in processes):
        time.sleep(0.5)
finally:
    for process in reversed(processes):
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
sys.exit(0 if stopping else 1)
