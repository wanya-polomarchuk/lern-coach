"""Die Mac-App bauen und dafür sorgen, dass sie beim Anmelden startet.

Hintergrundjobs von launchd dürfen den Ordner "Dokumente" nicht lesen. Deshalb startet
launchd nur die App; sie bekommt die Erlaubnis und plant dann selbst (coachlib/web.py).
"""

import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import config

APP = Path.home() / "Applications" / "Coach.app"
BINARY = APP / "Contents" / "MacOS" / "Coach"
SOURCES = Path(__file__).with_name("mac")
BUNDLE_ID = "de.lerncoach.app"
AGENTS = Path.home() / "Library" / "LaunchAgents"
AGENT = AGENTS / f"{BUNDLE_ID}.plist"
OLD_AGENT = AGENTS / "de.lerncoach.plan.plist"  # frühere Automatik, lief nie


class AppError(Exception):
    pass


def _run(*command):
    result = subprocess.run([str(c) for c in command], capture_output=True, text=True)
    if result.returncode:
        raise AppError(f"{command[0]}: {(result.stderr or result.stdout).strip()[-800:]}")


def fingerprint() -> str:
    """Ändert sich nur, wenn die App wirklich neu gebaut werden muss.

    Wichtig, weil macOS nach jedem Neubau wieder nach dem Ordnerzugriff fragt.
    """
    parts = [(SOURCES / name).read_bytes() for name in ("Coach.swift", "icon.swift")]
    parts += [str(config.ROOT).encode(), sys.executable.encode()]
    return hashlib.sha256(b"\0".join(parts)).hexdigest()


def info_plist() -> dict:
    return {
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleName": "Coach",
        "CFBundleExecutable": "Coach",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": "1.0",
        "CFBundleIconFile": "Coach",
        "LSMinimumSystemVersion": "13.0",
        "NSHighResolutionCapable": True,
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
        "NSDocumentsFolderUsageDescription": "Der Coach liest und speichert deinen Lernstand im Projektordner.",
        "CoachProjekt": str(config.ROOT),
        "CoachPython": sys.executable,
        "CoachStand": fingerprint(),
    }


def installed() -> dict:
    try:
        return plistlib.loads((APP / "Contents" / "Info.plist").read_bytes())
    except (OSError, plistlib.InvalidFileException):
        return {}


def _icon(folder: Path, target: Path) -> None:
    picture, iconset = folder / "icon.png", folder / "Coach.iconset"
    try:
        _run("swift", SOURCES / "icon.swift", picture)
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            for scale, suffix in ((1, ""), (2, "@2x")):
                _run("sips", "-z", size * scale, size * scale, picture,
                     "--out", iconset / f"icon_{size}x{size}{suffix}.png")
        _run("iconutil", "-c", "icns", iconset, "-o", target)
    except AppError as error:
        print(f"Ohne eigenes Symbol: {error}")


def quit_app() -> None:
    subprocess.run(["pkill", "-f", "^" + re.escape(str(BINARY))], capture_output=True)


def build() -> bool:
    """Baut die App, falls nötig. True, wenn neu gebaut wurde."""
    if sys.platform != "darwin":
        raise AppError("Die App gibt es nur für den Mac. Nimm ./coach web")
    if BINARY.exists() and installed().get("CoachStand") == fingerprint():
        return False
    if APP.exists() and installed().get("CFBundleIdentifier") != BUNDLE_ID:
        raise AppError(f"{APP} ist eine andere App. Bitte umbenennen.")
    if not shutil.which("swiftc"):
        raise AppError("Swift fehlt (xcode-select --install). Ohne App geht: ./coach web")
    print("Baue die App ...")
    with tempfile.TemporaryDirectory() as folder:
        bundle = Path(folder) / "Coach.app"
        contents = bundle / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        (contents / "Resources").mkdir()
        _run("swiftc", "-O", "-o", contents / "MacOS" / "Coach", SOURCES / "Coach.swift")
        _icon(Path(folder), contents / "Resources" / "Coach.icns")
        (contents / "Info.plist").write_bytes(plistlib.dumps(info_plist()))
        _run("codesign", "--force", "--sign", "-", bundle)
        quit_app()
        APP.parent.mkdir(parents=True, exist_ok=True)
        if APP.exists():
            shutil.rmtree(APP)
        shutil.move(str(bundle), APP)
    return True


def launch() -> None:
    build()
    _run("open", APP)


def remove_agents() -> None:
    for agent in (AGENT, OLD_AGENT):
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{agent.stem}"], capture_output=True)
        agent.unlink(missing_ok=True)


def install() -> None:
    """Bauen, beim Anmelden starten lassen und gleich öffnen."""
    build()
    remove_agents()
    AGENTS.mkdir(parents=True, exist_ok=True)
    AGENT.write_bytes(plistlib.dumps({
        "Label": BUNDLE_ID,
        "ProgramArguments": ["/usr/bin/open", "-g", str(APP), "--args", "--hintergrund"],
        "RunAtLoad": True,
    }))
    for attempt in range(3):  # direkt nach "bootout" lehnt launchd manchmal kurz ab
        try:
            _run("launchctl", "bootstrap", f"gui/{os.getuid()}", AGENT)
            break
        except AppError:
            if attempt == 2:
                raise
            time.sleep(1)
    time.sleep(2)
    launch()


def uninstall() -> None:
    remove_agents()
    quit_app()
