"""Construct a fixed mount list from root-owned release data."""
import hashlib
import json
from pathlib import Path
import stat

BINARY = Path("/opt/codex-jarvis/0.171.0/bin/codex")
CA = Path("/etc/ssl/certs/ca-certificates.crt")


def protected(path, *, executable=False):
    for ancestor in path.parents:
        st = ancestor.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid or st.st_mode & 0o022:
            raise ValueError("unsafe_pin_directory")
    st = path.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_uid or st.st_nlink != 1
            or st.st_mode & (0o222 if executable else 0o022)):
        raise ValueError("unsafe_pin_file")


def build_layout(packet, repo, campaign, grant, auth=None):
    protected(BINARY, executable=True)
    protected(CA)
    for path, expected in ((BINARY, json.loads(packet.read("binary-pins.json"))[0][2]),
                           (CA, (packet.release / "ca.sha256").read_text().strip())):
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("release_pin_mismatch")

    argv = json.loads(packet.read("namespace-argv.json"))
    index = argv.index("/fixture")
    argv[index-1:index+1] = ["--ro-bind", str(repo), "/fixture"]
    mounts = ["--bind", str(campaign), "/home/lab/codex",
              "--ro-bind", str(packet.release), "/worker",
              "--ro-bind", str(packet.release/"containment/candidate.toml"), "/home/lab/codex/config.toml",
              "--ro-bind", str(packet.release/"containment/model-catalog.json"), "/policy/model-catalog.json",
              "--ro-bind", str(grant), "/policy/window.json",
              "--size", str(16 << 20), "--tmpfs", "/home/lab/codex/log",
              "--size", str(1 << 20), "--tmpfs", "/home/lab/codex/skills",
              "--remount-ro", "/home/lab/codex/skills", "--setenv", "RUST_LOG", "off"]
    if auth is not None:
        mounts += ["--ro-bind", str(auth), "/home/lab/codex/auth.json",
                   "--ro-bind", str(repo.parent/"gate"), "/transport/gate",
                   "--ro-bind", str(CA), str(CA)]
    else:
        # An execution bind mount may leave an empty auth.json mountpoint.
        mounts += ["--ro-bind", str(packet.release/"empty-auth.json"), "/home/lab/codex/auth.json"]
    index = argv.index("--chdir")
    argv[index:index] = mounts
    argv[-1:] = ["/worker/native.py"] + (["--history-only"] if auth is None else [])
    return argv
