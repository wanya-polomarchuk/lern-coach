"""Geheimnisse (Untis-Schlüssel, Google-Token) im macOS-Schlüsselbund."""

import subprocess

SERVICE = "lern-coach"


def _quote(value: str) -> str:
    if "\n" in value:
        raise ValueError("Geheimnis darf keinen Zeilenumbruch enthalten")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def set_secret(name: str, value: str) -> None:
    # Über stdin, damit das Geheimnis nicht in der Prozessliste auftaucht.
    command = f"add-generic-password -U -s {SERVICE} -a {name} -w {_quote(value)}\n"
    subprocess.run(["security", "-i"], input=command, text=True, capture_output=True, check=True)
    if get_secret(name) != value:
        raise RuntimeError("Der Schlüsselbund hat das Geheimnis nicht gespeichert.")


def get_secret(name: str) -> str | None:
    result = subprocess.run(
        ["security", "find-generic-password", "-s", SERVICE, "-a", name, "-w"],
        capture_output=True, text=True)
    return result.stdout.rstrip("\n") if result.returncode == 0 else None


def delete_secret(name: str) -> None:
    subprocess.run(["security", "delete-generic-password", "-s", SERVICE, "-a", name],
                   capture_output=True)
