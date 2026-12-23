"""Starts financetoday. The first run installs packages and asks for your SEC contact."""
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def free_port():
    """Skips ports in use, so an older copy that is still running can't be opened by mistake."""
    for port in range(8000, 8050):
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    sys.exit("Too many copies are running. Close the other windows and try again.")


def ensure_packages():
    try:
        import fastapi, httpx, uvicorn  # noqa: F401
        return
    except ImportError:
        pass
    in_venv = sys.prefix != sys.base_prefix
    if os.name != "nt" and not in_venv:
        # Mac and Linux often block installs into the system Python
        py = ROOT / ".venv" / "bin" / "python"
        if not py.exists():
            subprocess.check_call([sys.executable, "-m", "venv", str(ROOT / ".venv")])
        os.execv(str(py), [str(py), str(ROOT / "start.py"), *sys.argv[1:]])
    print("Installing packages. This happens once.")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")])


def ensure_contact():
    from app.sec import contact, save_setting
    if "@" in contact():
        return
    print("The SEC asks every tool to say who is using it. This is saved only on this computer.")
    name = input("Your name: ").strip() or "financetoday user"
    email = ""
    while "@" not in email:
        email = input("Your email: ").strip()
    save_setting("SEC_USER_AGENT", f"{name} {email}")


def open_when_ready(url):
    for _ in range(60):
        try:
            urllib.request.urlopen(url, timeout=1)
            webbrowser.open(url)
            return
        except OSError:
            time.sleep(0.5)


if __name__ == "__main__":
    os.chdir(ROOT)
    if "demo" in sys.argv[1:]:
        os.environ["DEMO"] = "1"
    ensure_packages()
    if os.environ.get("DEMO") != "1":
        ensure_contact()
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    print(f"\nfinancetoday version 9 is starting at {url}\nKeep this window open while you use it. Close it to stop.\n")
    threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    import uvicorn
    uvicorn.run("app.main:app", port=port, log_level="warning")
