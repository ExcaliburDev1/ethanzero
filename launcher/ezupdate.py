"""EthanZero updater.

An update server is any HTTPS address that serves a manifest.json like:

    {"version": "1.2.0",
     "url": "https://example.com/ethanzero/ethanzero-1.2.0.tar.gz",
     "sha256": "<hex digest of the tarball>",
     "notes": "What changed"}

make-release.sh builds the tarball and manifest for you. Upload both anywhere
that serves plain files over HTTPS (a GitHub release, a web host, a NAS).

Installed versions live in /opt/ethanzero/releases/<version>/ and
/opt/ethanzero/current points at the one in use, so a bad update can be undone
by pointing the link back.
"""

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

APP_ROOT = Path(os.environ.get("ETHANZERO_ROOT", "/opt/ethanzero"))
HERE = Path(__file__).resolve().parent


def current_version():
    try:
        return (HERE / "VERSION").read_text().strip()
    except OSError:
        return "0.0.0"


def _vtuple(v):
    out = []
    for part in v.split("."):
        num = "".join(ch for ch in part if ch.isdigit())
        out.append(int(num) if num else 0)
    return tuple(out)


def _get(url, timeout=15):
    if not url.startswith("https://"):
        raise ValueError("Update server must start with https://")
    req = urllib.request.Request(url, headers={"User-Agent": "EthanZero-updater"})
    return urllib.request.urlopen(req, timeout=timeout)


def check(server_url):
    """Return (manifest, is_newer). server_url is the manifest URL or its folder."""
    url = server_url if server_url.endswith(".json") else server_url.rstrip("/") + "/manifest.json"
    with _get(url) as r:
        manifest = json.loads(r.read().decode())
    for key in ("version", "url", "sha256"):
        if key not in manifest:
            raise ValueError(f"manifest.json is missing '{key}'")
    return manifest, _vtuple(manifest["version"]) > _vtuple(current_version())


def install(manifest, progress=lambda text: None):
    """Download, verify and switch to the new version. Restart the launcher after."""
    version = manifest["version"]
    if not all(ch.isalnum() or ch in ".-_" for ch in version):
        raise ValueError("Bad version name in manifest")
    releases = APP_ROOT / "releases"
    target = releases / version
    with tempfile.TemporaryDirectory() as tmp:
        tarball = Path(tmp) / "update.tar.gz"
        progress("Downloading…")
        digest = hashlib.sha256()
        with _get(manifest["url"], timeout=60) as r, open(tarball, "wb") as f:
            while chunk := r.read(65536):
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != manifest["sha256"].lower():
            raise ValueError("Download is damaged (checksum mismatch)")
        progress("Installing…")
        staging = Path(tmp) / "new"
        staging.mkdir()
        with tarfile.open(tarball) as t:
            t.extractall(staging, filter="data")
        if not (staging / "ethanzero.py").exists():
            raise ValueError("Update does not contain ethanzero.py")
        (staging / "VERSION").write_text(version + "\n")
        if target.exists():
            shutil.rmtree(target)
        releases.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staging), target)
    current = APP_ROOT / "current"
    if current.is_symlink():  # remember the old version so a bad update can roll back
        prev_tmp = APP_ROOT / "previous.new"
        if prev_tmp.is_symlink() or prev_tmp.exists():
            prev_tmp.unlink()
        prev_tmp.symlink_to(os.readlink(current))
        os.replace(prev_tmp, APP_ROOT / "previous")
    link_tmp = APP_ROOT / "current.new"
    if link_tmp.is_symlink() or link_tmp.exists():
        link_tmp.unlink()
    link_tmp.symlink_to(target)
    os.replace(link_tmp, APP_ROOT / "current")
    # optional post-install hook shipped inside the release
    hook = target / "post-update.sh"
    if hook.exists():
        progress("Finishing…")
        subprocess.run(["sh", str(hook)], timeout=600)
    progress(f"Updated to {version}")
    return version


def system_update(state):
    """Raspberry Pi OS package updates (apt), with progress and safe cancel.

    `state` is a dict the launcher reads: text, pct (0-100), can_cancel,
    proc (the running apt-get), cancelled (set by the launcher).
    Cancelling is only allowed while checking and downloading; once packages
    start installing it must finish, or the system could break.
    """
    def cancelled():
        return state.get("cancelled")

    state.update(text="Checking for updates...", pct=2, can_cancel=True)
    p = subprocess.Popen(["sudo", "-n", "apt-get", "update"], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, stdin=subprocess.DEVNULL)
    state["proc"] = p
    p.wait()
    if cancelled():
        return "Cancelled. Nothing was changed."
    if p.returncode != 0:
        raise RuntimeError("Couldn't reach the update server. Check the Wi-Fi.")
    sim = subprocess.run(["apt-get", "-s", "upgrade"], capture_output=True, text=True)
    count = sum(1 for line in sim.stdout.splitlines() if line.startswith("Inst "))
    if count == 0:
        return "Raspberry Pi OS is up to date!"
    state.update(text=f"{count} updates found", pct=5)
    p = subprocess.Popen(["sudo", "-n", "apt-get", "-y", "-o", "APT::Status-Fd=1",
                          "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold",
                          "upgrade"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, stdin=subprocess.DEVNULL)
    state["proc"] = p
    for line in p.stdout:
        parts = line.strip().split(":", 3)
        if len(parts) == 4 and parts[0] == "dlstatus" and state["can_cancel"]:
            try:
                state.update(text="Downloading updates", pct=5 + float(parts[2]) * 0.45)
            except ValueError:
                pass
        elif len(parts) == 4 and parts[0] == "pmstatus":
            state["can_cancel"] = False  # installing now: must not be stopped
            try:
                state.update(text=f"Installing {parts[1]}", pct=50 + float(parts[2]) * 0.5)
            except ValueError:
                pass
    p.wait()
    if cancelled() and state["can_cancel"]:
        return "Cancelled. Nothing was changed."
    if p.returncode != 0:
        raise RuntimeError("Update failed. Try 'sudo apt upgrade' over SSH.")
    state.update(pct=100)
    return f"Installed {count} updates!"
