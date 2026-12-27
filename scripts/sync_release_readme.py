"""Synchronize README metadata from the latest stable GitHub Release."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zlib

START = "<!-- release-metadata:start -->"
END = "<!-- release-metadata:end -->"
MAX_SIZE = 128 * 1024 * 1024


def bps_crcs(data):
    if len(data) < 19 or data[:4] != b"BPS1":
        raise ValueError("File non valido: intestazione BPS1 mancante o patch incompleta")
    source, target, patch = struct.unpack("<III", data[-12:])
    if zlib.crc32(data[:-4]) != patch:
        raise ValueError("CRC32 della patch non valido")
    return f"{source:08X}", f"{target:08X}"


def inline_code(value):
    if not isinstance(value, str) or not value or any(c in value for c in ("\n", "\r", "`")):
        raise ValueError("Nome o tag Release non valido")
    return "`" + value + "`"


def render(old, release, asset, data):
    if release.get("draft") or release.get("prerelease"):
        raise ValueError("La Release non è stabile")
    if len(data) != asset["size"]:
        raise ValueError("Download incompleto: dimensione diversa da quella dichiarata")
    digest = asset.get("digest")
    if digest and digest != "sha256:" + hashlib.sha256(data).hexdigest():
        raise ValueError("SHA256 non corrispondente a quello pubblicato da GitHub")
    source, target = bps_crcs(data)
    if old.count(START) != 1 or old.count(END) != 1 or old.index(START) >= old.index(END):
        raise ValueError("Marcatori del README mancanti, duplicati o non validi")
    block = "\n".join([
        START,
        "### Ultima Release stabile",
        "",
        "**Versione della traduzione:** " + inline_code(release["tag_name"]),
        "",
        "**Nome della patch:** " + inline_code(asset["name"]),
        "",
        "### Controllo di compatibilità",
        "",
        "| File | CRC32 |",
        "|---|---|",
        f"| ROM inglese richiesta | `{source}` |",
        f"| ROM italiana risultante | `{target}` |",
        "",
        "I CRC32 sono estratti automaticamente dalla patch BPS dell'ultima Release stabile.",
        END,
    ])
    return old[:old.index(START)] + block + old[old.index(END) + len(END):]


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Repository non valida")
    release = json.loads(subprocess.check_output([
        "gh", "api", f"repos/{repo}/releases/latest",
    ]))
    if release.get("draft") or release.get("prerelease"):
        raise ValueError("La Release non è stabile")
    assets = [a for a in release["assets"] if a["name"].lower().endswith(".bps") and a.get("state") == "uploaded"]
    if len(assets) != 1:
        raise ValueError(f"Atteso un solo file BPS nella Release stabile, trovati {len(assets)}")
    asset = assets[0]
    if not 19 <= asset["size"] <= MAX_SIZE:
        raise ValueError("Dimensione della patch fuori dai limiti consentiti")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "patch.bps"
        subprocess.run([
            "curl", "--fail", "--silent", "--show-error", "--location",
            "--retry", "3", "--max-time", "120",
            "--max-filesize", str(MAX_SIZE),
            "--output", str(path), "--", asset["browser_download_url"],
        ], check=True)
        data = path.read_bytes()
    readme = Path("README.md")
    old = readme.read_text(encoding="utf-8")
    new = render(old, release, asset, data)
    if old != new:
        readme.write_text(new, encoding="utf-8")
    print("Release:", release["tag_name"])
    print("Patch:", asset["name"])
    print("CRC32 inglese / italiano:", *bps_crcs(data))


if __name__ == "__main__":
    main()
