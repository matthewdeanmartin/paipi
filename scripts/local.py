"""
Give PAIPI a name, a trusted certificate and a place in Windows startup.

make local, local-status, local-restart and local-remove. The site is then at
https://paipi.local/ on this computer only. NullPointer does the same for itself.
"""

from __future__ import annotations

import contextlib
import ctypes
import getpass
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xml.sax.saxutils import escape

NAME = "paipi.local"
# Its own loopback address, so port 443 does not clash with other local sites.
ADDRESS = "127.0.0.4"
PORT = 443
TASK = "PAIPI"

REPO = Path(__file__).resolve().parent.parent
HOSTS = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/drivers/etc/hosts"
TLS = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "paipi" / "tls"
CERT, KEY = TLS / "cert.pem", TLS / "key.pem"
LOG = REPO / "logs" / "local.log"


def is_line(line: str) -> bool:
    """Whether a hosts line is the one for this site."""
    return line.partition("#")[0].lower().split() == [ADDRESS, NAME]


def is_mapped() -> bool:
    """Whether Windows knows the name."""
    return any(map(is_line, HOSTS.read_text("utf-8", "replace").splitlines()))


def edit_hosts(step: str) -> None:
    """Add or remove the one line. Needs administrator rights, and keeps the rest."""
    data = HOSTS.read_bytes()
    if step == "hosts-add":
        if not is_mapped():
            gap = b"" if not data or data.endswith(b"\n") else b"\r\n"
            with HOSTS.open("ab") as f:
                f.write(gap + f"{ADDRESS} {NAME}\r\n".encode())
        return
    lines = data.splitlines(keepends=True)
    HOSTS.write_bytes(b"".join(x for x in lines if not is_line(x.decode("latin-1"))))


def change_hosts(step: str) -> None:
    """Edit the hosts file, asking Windows for permission if that is needed."""
    if ctypes.windll.shell32.IsUserAnAdmin():
        edit_hosts(step)
        return
    script = str(Path(__file__).resolve()).replace("'", "''")
    python = sys.executable.replace("'", "''")
    command = (
        "Start-Process -Wait -WindowStyle Hidden -Verb RunAs "
        f"-FilePath '{python}' -ArgumentList '\"{script}\" {step}'"
    )
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], check=False)


def certificate() -> None:
    """Make a certificate with the authority mkcert already set up here."""
    # mkcert certificates last 825 days, so the file's age tells enough.
    renew_after = (825 - 30) * 86400
    if (
        CERT.exists()
        and KEY.exists()
        and time.time() - CERT.stat().st_mtime < renew_after
    ):
        return
    TLS.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["mkcert", "-cert-file", CERT, "-key-file", KEY, NAME, ADDRESS], check=True
    )


def listens() -> bool:
    """Whether the site accepts connections."""
    try:
        with socket.create_connection((ADDRESS, PORT), timeout=1):
            return True
    except OSError:
        return False


def until(want: bool, seconds: float) -> bool:
    """Wait for the site to come up or go away."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if listens() == want:
            return True
        time.sleep(0.25)
    return False


def schtasks(*args: str) -> subprocess.CompletedProcess[str]:
    """Run schtasks and return what it says."""
    return subprocess.run(
        ["schtasks.exe", *args], capture_output=True, text=True, check=False
    )


def definition() -> str:
    """
    Describe the task: this user, after sign-in, because the API key is theirs.

    It repeats every five minutes and is ignored while running, so a crash does not
    take the site away for long. The default priority of a task is so low that the site
    stops answering while something else keeps the computer busy, so it asks for normal.
    """
    user = escape(f"{os.environ.get('USERDOMAIN', '.')}\\{getpass.getuser()}")
    args = escape(f'--headless "{sys.executable}" scripts\\local.py serve')
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>PAIPI at https://{NAME}/</Description></RegistrationInfo>
  <Triggers><LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId><Delay>PT15S</Delay>
    <Repetition><Interval>PT5M</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
  </LogonTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Enabled>true</Enabled>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>C:\\Windows\\System32\\conhost.exe</Command>
    <Arguments>{args}</Arguments>
    <WorkingDirectory>{escape(str(REPO))}</WorkingDirectory>
  </Exec></Actions>
</Task>"""


def start() -> None:
    """Start the task and wait for the site."""
    # Windows ignores a start for a moment after the last run ends, so ask again.
    for _ in range(6):
        run = schtasks("/Run", "/TN", TASK)
        if run.returncode:
            raise SystemExit(run.stderr.strip())
        if until(True, 10):
            print(f"https://{NAME}/")
            return
    raise SystemExit(f"It did not start. See {LOG}")


def stop() -> None:
    """End the task and the site, and wait until the port is free."""
    schtasks("/End", "/TN", TASK)
    # That ends conhost but not what runs in it. Nothing else has this address.
    listing = subprocess.run(
        ["netstat.exe", "-ano", "-p", "TCP"], capture_output=True, text=True, check=True
    )
    for line in listing.stdout.splitlines():
        match line.split():
            case ["TCP", address, "0.0.0.0:0", _, pid] if (
                address == f"{ADDRESS}:{PORT}"
            ):
                # Denied or gone means that it is on its way out already.
                with contextlib.suppress(OSError):
                    os.kill(int(pid), signal.SIGTERM)
    if not until(False, 60):
        raise SystemExit("The running copy did not stop.")


def install() -> None:
    """Set everything up. Safe to repeat."""
    certificate()
    if not is_mapped():
        change_hosts("hosts-add")
    if not is_mapped():
        raise SystemExit(
            "The name is not set up. Allow the Windows prompt, or add this line to "
            f"{HOSTS} as an administrator:\n{ADDRESS} {NAME}"
        )
    stop()
    with tempfile.TemporaryDirectory() as folder:
        xml = Path(folder) / "task.xml"
        xml.write_text(definition(), encoding="utf-16")
        made = schtasks("/Create", "/F", "/TN", TASK, "/XML", str(xml))
    if made.returncode:
        raise SystemExit(made.stderr.strip())
    start()


def status() -> None:
    """Say what is set up."""
    print("Name       ", NAME if is_mapped() else "not set up")
    print("Certificate", CERT if CERT.exists() else "none")
    at_sign_in = schtasks("/Query", "/TN", TASK).returncode == 0
    print("At sign-in ", "yes" if at_sign_in else "no")
    print("Running    ", f"https://{NAME}/" if listens() else "no")


def remove() -> None:
    """Undo install. Searches and packages stay."""
    stop()
    schtasks("/Delete", "/F", "/TN", TASK)
    if is_mapped():
        change_hosts("hosts-remove")
    for file in (CERT, KEY):
        file.unlink(missing_ok=True)
    status()


def serve() -> None:
    """Run the site. The task does this, with no window to print to."""
    LOG.parent.mkdir(exist_ok=True)
    sys.stdout = sys.stderr = LOG.open("w", encoding="utf-8", buffering=1)
    os.chdir(REPO)
    sys.path.insert(0, str(REPO))
    import uvicorn

    uvicorn.run(
        "paipi.main:app",
        host=ADDRESS,
        port=PORT,
        ssl_certfile=str(CERT),
        ssl_keyfile=str(KEY),
        # Colors would end up in the log file.
        use_colors=False,
    )


def main() -> None:
    """Run one step."""
    step = sys.argv[1] if len(sys.argv) > 1 else "status"
    if sys.platform != "win32":
        raise SystemExit("This is for Windows. Elsewhere, run: make start")
    if step in ("hosts-add", "hosts-remove"):
        edit_hosts(step)
        return
    steps = {"install": install, "status": status, "remove": remove, "serve": serve}
    if step == "restart":
        stop()
        start()
    elif step in steps:
        steps[step]()
    else:
        raise SystemExit(
            f"Unknown step {step}. Use one of: {', '.join(steps)}, restart"
        )


if __name__ == "__main__":
    main()
