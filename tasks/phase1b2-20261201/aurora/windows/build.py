"""Build a portable Windows x64 development ZIP from two verified distribution archives."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import tarfile
import zipfile

HERE = Path(__file__).resolve().parent
DESKTOP = HERE.parent
ELECTRON_VERSION = "42.11.18"
ELECTRON_SHA256 = "95db2e9cdbe61d292f28ba42e863518b605115a79e6aebb3c21d5a99b28f35ba"


def put(output, name, data):
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.create_system = 0
    info.external_attr = 0x20
    output.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)


def build(electron, ws, destination):
    lock = json.loads((DESKTOP / "package-lock.json").read_bytes())["packages"]
    if lock["node_modules/electron"]["version"] != ELECTRON_VERSION:
        raise ValueError("Review the Windows runtime checksum for the new lock")
    with electron.open("rb") as runtime, ws.open("rb") as dependency:
        if hashlib.file_digest(runtime, "sha256").hexdigest() != ELECTRON_SHA256:
            raise ValueError("Electron Windows distribution checksum mismatch")
        actual = base64.b64encode(hashlib.file_digest(dependency, "sha512").digest()).decode()
        if lock["node_modules/ws"]["integrity"] != "sha512-" + actual:
            raise ValueError("ws tarball does not match the npm lock")
        runtime.seek(0)
        dependency.seek(0)
        with destination.open("x+b") as file:
            try:
                shutil.copyfileobj(runtime, file)
                with zipfile.ZipFile(file, "a") as archive, tarfile.open(fileobj=dependency, mode="r:gz") as package:
                    app = "resources/app/"
                    metadata = json.loads((DESKTOP / "package.json").read_bytes())
                    put(archive, app + "package.json", json.dumps({
                        "name": metadata["name"], "version": metadata["version"], "main": "entry.cjs"
                    }).encode())
                    put(archive, app + "entry.cjs", (HERE / "entry.cjs").read_bytes())
                    for name in ("backend.js", "main.js", "window-state.js", "preload.js", "gui-probe.cjs", "response-check.cjs",
                                 "renderer/dashboard.js", "renderer/themes/tokens.css", "renderer/themes/aurora-hud.css",
                                 "renderer/themes/LICENSE-Aurora.txt",
                                 "renderer/index.html", "renderer/hud.js", "renderer/hud.css"):
                        put(archive, app + name, (DESKTOP / name).read_bytes())
                    put(archive, app + "LICENSE-JARVIS.txt", (DESKTOP.parents[1] / "LICENSE").read_bytes())
                    for member in sorted(package, key=lambda m: m.name):
                        if member.isfile() and member.name.startswith("package/"):
                            name = member.name.removeprefix("package/")
                            if ".." in Path(name).parts or "\\" in name or name.startswith("/"):
                                raise ValueError("Invalid package entry")
                            put(archive, app + "node_modules/ws/" + name, package.extractfile(member).read())
                    for name in ("Start-Jarvis.ps1", "README.md"):
                        put(archive, name, (HERE / name).read_bytes())
            except BaseException:
                file.close()
                destination.unlink()
                raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("electron_zip", type=Path)
    parser.add_argument("ws_tgz", type=Path)
    parser.add_argument("output_zip", type=Path)
    args = parser.parse_args()
    build(args.electron_zip, args.ws_tgz, args.output_zip)
