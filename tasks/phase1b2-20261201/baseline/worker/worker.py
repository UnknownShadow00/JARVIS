"""Fixed stdio launcher, installed only after approval under root custody."""
import collections
import fcntl
import hashlib
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile

BUDGET = "jarvis-phase1a-two-turn-budget"
STORES = ("phase1a6-subscription","phase1a7-subscription")
ALLOWED = {"config.toml","auth.json","auth.json.lock","auth.lock","log","tmp",".last_auth_refresh",
           BUDGET,"sessions","state_5.sqlite","state_5.sqlite-shm","state_5.sqlite-wal",
           "logs_1.sqlite","logs_1.sqlite-wal","logs_1.sqlite-shm","installation_id",
           "session_index.jsonl","version.json","models_cache.json"}
RUNTIME_DATABASES = ("goals_1","logs_2","memories_1","queue_1","thread_history_1")
ALLOWED.update(name+".sqlite"+suffix for name in RUNTIME_DATABASES for suffix in ("","-shm","-wal"))
ALLOWED.update({".sandbox_migration","thread-writer-locks","skills"})
DIRECTORIES = {"log","tmp",BUDGET,"sessions","skills","thread-writer-locks"}

def mask_skills(argv, empty):
    index = argv.index("--chdir")
    argv[index:index] = ["--ro-bind", str(empty), "/home/lab/codex/skills"]

SAFE_ENV = {"PATH":"/usr/bin:/bin","LC_ALL":"C"}


RELEASE = Path("/opt/jarvis-provider/phase1b")
RELEASE_FILES = ("worker.py", "edge.py", "ca.sha256", "containment/namespace-argv.json",
                 "containment/binary-pins.json", "containment/candidate.toml", "containment/model-catalog.json",
                 "containment/layout.py", "containment/origin_gate.py", "containment/private_proxy.py")


def trusted_release():
    try:
        for path in (*RELEASE.parents, RELEASE, RELEASE/"containment"):
            info = path.lstat()
            if info.st_uid != 0 or info.st_mode & 0o022 or not stat.S_ISDIR(info.st_mode):
                return False
        for name in RELEASE_FILES:
            info = (RELEASE/name).lstat()
            if info.st_uid != 0 or info.st_mode & 0o022 or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return False
    except OSError:
        return False
    return True


class WorkerStop(Exception):
    pass


def ensure(ok, reason):
    if not ok:
        raise WorkerStop(reason)


def private_dir(p, uid):
    s=p.lstat()
    ensure(stat.S_ISDIR(s.st_mode) and s.st_uid==s.st_gid==uid and stat.S_IMODE(s.st_mode)==0o700,
           "unsafe_custody")


def private_entry(p, uid):
    s=p.lstat()
    mode = stat.S_IMODE(s.st_mode)
    # 0.171.0 creates only this non-credential metadata file as 0644. The checked
    # 0700 ancestors prevent traversal and single-link ownership excludes other paths.
    native_id = p.name == "installation_id" and stat.S_ISREG(s.st_mode) and mode == 0o644
    ensure(s.st_uid==s.st_gid==uid and (native_id or not mode & 0o077)
           and (stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode) and s.st_nlink==1), "unsafe_custody")


class Packet:
    def read(self, name):
        return (Path(__file__).with_name("containment") / name).read_bytes()


def custody_directory(parent):
    matches = []
    for name in STORES:
        directory = parent / name
        if not os.path.lexists(directory):
            continue
        private_dir(directory, 1002)
        for item in directory.iterdir():
            ensure(item.name in ALLOWED, "unknown_store_entry")
            private_entry(item, 1002)
            ensure(item.is_dir() == (item.name in DIRECTORIES), "unsafe_store_entry")
        if (directory / "auth.json").is_file():
            matches.append(directory)
    ensure(len(matches) == 1, "existing_subscription_required")
    ensure((matches[0] / "config.toml").is_file(), "configuration_required")
    return matches[0]


def main():
    ensure(sys.argv[1:] in ([], ["--history-only"]) and os.getuid() == os.geteuid() == os.getgid() == os.getegid() == 1002
           and set(os.getgroups()) <= {1002}, "worker_identity")
    ensure(Path(__file__).absolute() == RELEASE/"worker.py" and trusted_release(), "untrusted_release")
    def stop(_signum, _frame):
        raise WorkerStop("worker_stopping")
    signal.signal(signal.SIGTERM, stop)
    os.umask(0o077)
    parent = Path("/home/codex-jarvis/codex")
    private_dir(parent.parent, 1002)
    private_dir(parent, 1002)
    fd = os.open(parent, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for entry in Path("/proc").glob("[0-9]*"):
            try:
                ensure(int(entry.name) == os.getpid() or entry.stat().st_uid != 1002, "worker_busy")
            except FileNotFoundError:
                continue
        custody = custody_directory(parent)
        packet = Packet()
        sys.path.insert(0, str(Path(__file__).with_name("containment")))
        from layout import build_layout
        from origin_gate import OriginGate
        with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="jarvis-codex-") as tmp:
            base = Path(tmp)
            repo = base / "fixture"
            repo.mkdir(mode=0o700)
            subprocess.run(["/usr/bin/git", "init", "--quiet", "--template=", str(repo)],
                           cwd="/", env={**SAFE_ENV, "HOME": tmp, "GIT_CONFIG_NOSYSTEM": "1",
                           "GIT_CONFIG_GLOBAL": "/dev/null"}, timeout=5, check=True,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            inner = base / "app.py"
            inner.write_bytes(packet.read("private_proxy.py") +
                b"\n" + Path(__file__).with_name("edge.py").read_bytes() +
                ("\nraise SystemExit(serve(['/bin/codex','app-server','--listen','stdio://'], " +
                 repr(sys.argv[1:] == ["--history-only"]) + "))\n").encode())
            empty = base / "empty"
            empty.mkdir()
            gate = OriginGate(base / "gate")
            gate.events = collections.deque(maxlen=32)
            try:
                argv, _, ca = build_layout(packet, base, repo, custody)
                ensure(hashlib.sha256(ca.read_bytes()).hexdigest() ==
                       Path(__file__).with_name("ca.sha256").read_text().strip(), "ca_pin")
                mask_skills(argv, empty)
                i = argv.index("--chdir")
                argv[i:i] = ["--ro-bind", str(inner), "/worker.py", "--tmpfs", "/home/lab/codex/log",
                             "--setenv", "RUST_LOG", "off"]
                argv[-1] = "/worker.py"
                return subprocess.run(argv, env=SAFE_ENV, cwd="/", stderr=subprocess.DEVNULL, timeout=125).returncode
            finally:
                gate.close()
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(78)
