"""The pinned tools the lab grades with, installed only if every checksum matches.

`python3 -m reliability_lab.tools install` downloads them from the official releases (Linux x86_64).
Each file is checked again before use, so a changed or different version stops the lab.
"""
import functools
import hashlib
import io
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

from . import sandbox

GITHUB = "https://github.com"
# (download URL, SHA-256 of the download, {file name: SHA-256 of the file})
PINS = [
    (f"{GITHUB}/luau-lang/luau/releases/download/0.751/luau-ubuntu.zip",
     "5078ded062b0fbc9a9250974b4bcaa6cd10886c24ca4cefa75ef6ab6bd4af1e9",
     {"luau": "2df43919213daf7cd84b822f96793c8382da5c8c6ae17d41d99ba1d6f48c6f58",
      "luau-analyze": "c1f227ba6039055903a4b008537ad310d7e95e6f1acb9f8d382ffb7f12c89c33",
      "luau-ast": "cb123d7f29a389172f6102125d40590a2a42f0e387eb74638ab0c5a5ef1dfd7f"}),
    (f"{GITHUB}/rojo-rbx/rojo/releases/download/v7.7.1/rojo-7.7.1-linux-x86_64.zip",
     "00feb4fa0829a1dd72b49df2639da519a352bfe13cadcd83969e2ba2bb5693c4",
     {"rojo": "cb997ef82543670e51f2114898950bcabf9911efc3bf44f798524833e0e47f6e"}),
    (f"{GITHUB}/JohnnyMorganz/luau-lsp/releases/download/1.70.1/luau-lsp-linux-x86_64.zip",
     "1a2ea1ae4f98f8946cefd970a4b54853e11ab4775e6932faa7f60cf920346567",
     {"luau-lsp": "949d94eccc8b84b486dc994002502bab0078d879bf571f29ad42ec90aa9f5004"}),
    # Roblox API type definitions, a plain file
    ("https://raw.githubusercontent.com/JohnnyMorganz/luau-lsp/1.70.1/scripts/globalTypes.d.luau",
     "2857efa8245485f8c25c19c018ee1ef9b46afab4efd2ea70fc3257cd3faf7080",
     {"globalTypes.d.luau": "2857efa8245485f8c25c19c018ee1ef9b46afab4efd2ea70fc3257cd3faf7080"}),
]
NAMES = {name: digest for _, _, files in PINS for name, digest in files.items()}


def folder():
    return Path(os.environ.get("ARL_TOOLS_DIR") or Path.home() / ".agent-reliability-lab" / "tools" / "pinned-1")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


@functools.cache
def _file_sha(path, stamp):
    return _sha(Path(path).read_bytes())


def path(name):
    """The verified tool, or SandboxError. Never a different version found somewhere else."""
    file = folder() / name
    if not file.is_file():
        raise sandbox.SandboxError(f"{name} is not installed: run `python3 -m reliability_lab.tools install`")
    info = file.stat()
    if _file_sha(str(file), (info.st_mtime_ns, info.st_size)) != NAMES[name]:
        raise sandbox.SandboxError(f"{name} does not match its pinned checksum; reinstall the tools")
    return file.resolve()


def mounts(*names):
    return [(path(name), f"/opt/luau/{name}") for name in names]


def versions():
    """Short checksums, recorded with every result so it can be replayed with the same tools."""
    return {name: digest[:12] for name, digest in NAMES.items()}


def install(target, source=None):
    """Verifies everything first and writes nothing if any checksum is wrong.

    `source` is a folder holding the downloads under their file names, for offline installs.
    """
    ready = {}
    for url, digest, files in PINS:
        name = url.rsplit("/", 1)[1]
        if source:
            data = (Path(source) / name).read_bytes()
        else:
            with urllib.request.urlopen(url, timeout=120) as response:
                data = response.read()
        if _sha(data) != digest:
            raise ValueError(f"checksum mismatch for {name}: nothing was installed")
        if name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for wanted in files:
                    ready[wanted] = archive.read(wanted)
        else:
            ready[name] = data
        for wanted, expected in files.items():
            if _sha(ready[wanted]) != expected:
                raise ValueError(f"checksum mismatch for {wanted}: nothing was installed")
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    for name, data in ready.items():
        (target / name).write_bytes(data)
        (target / name).chmod(0o644 if name.endswith(".luau") else 0o755)


def main(argv):
    if not argv or argv[0] != "install" or len(argv) > 2:
        print("usage: python3 -m reliability_lab.tools install [folder-with-downloads]")
        return 2
    try:
        install(folder(), argv[1] if len(argv) > 1 else None)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
        print(f"Not installed: {e}")
        return 1
    print(f"Installed and verified in {folder()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
