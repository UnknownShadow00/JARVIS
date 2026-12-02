"""Fixed stdio launcher, installed only after approval under root custody."""
import fcntl
import json
import resource
import time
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

SAFE_ENV = {"PATH":"/usr/bin:/bin","LC_ALL":"C"}


RELEASE = Path("/opt/jarvis-provider/phase1b")
RELEASE_FILES = ("worker.py", "edge.py", "native.py", "policy.py", "empty-auth.json", "ca.sha256",
                 "schema/AccountUpdatedNotification.json", "schema/GetAccountResponse.json",
                 "schema/GetAccountRateLimitsResponse.json", "containment/namespace-argv.json",
                 "containment/binary-pins.json", "containment/candidate.toml", "containment/model-catalog.json",
                 "containment/layout.py", "containment/origin_gate.py", "containment/private_proxy.py")


def trusted_release():
    try:
        for path in (*RELEASE.parents, RELEASE, RELEASE/"containment", RELEASE/"schema"):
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
    release = RELEASE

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


WINDOW = Path("/etc/jarvis-phase1b2-window/active/one.json")


def open_campaign(parent, custody, history):
    # This directory is also the persistent one-shot interlock. Never clear it on failure.
    st = WINDOW.lstat()
    ensure(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_gid == 1002
           and stat.S_IMODE(st.st_mode) == 0o440 and st.st_nlink == 1 and st.st_size <= 4096,
           "owner_window_required")
    for path in WINDOW.parents:
        st = path.lstat()
        ensure(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022, "window_parent")
    window = json.loads(WINDOW.read_bytes())
    return claim_campaign(parent, custody, history, window)


def claim_campaign(parent, custody, history, window):
    auth = (custody / "auth.json").lstat()
    identity = [auth.st_dev, auth.st_ino, auth.st_ctime_ns, auth.st_size]
    campaign = parent / "phase1b2-attended"
    if history:
        private_dir(campaign, 1002)
        ensure(time.time() < window["history_until"], "history_expired")
        marker = campaign/"source.json"
        fd = os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(fd)
            ensure(stat.S_ISREG(st.st_mode) and st.st_uid == st.st_gid == 1002
                   and stat.S_IMODE(st.st_mode) == 0o600 and st.st_nlink == 1 and st.st_size < 256,
                   "campaign_binding_invalid")
            ensure(json.loads(stream.read(256)) == identity, "credential_store_changed")
    else:
        ensure(time.time() < window["execute_until"], "owner_window_expired")
        campaign.mkdir(mode=0o700)
        sync_dir(parent)
        with (campaign/"source.json").open("x") as out:
            json.dump(identity, out)
            out.flush()
            os.fsync(out.fileno())
        (campaign/"runtime").mkdir(mode=0o700)
        sync_dir(campaign)
    private_dir(campaign/"runtime", 1002)
    return campaign/"runtime"


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def apply_limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    for which, maximum in ((resource.RLIMIT_NOFILE, 256), (resource.RLIMIT_NPROC, 128),
                           (resource.RLIMIT_FSIZE, 64 << 20), (resource.RLIMIT_CPU, 120)):
        _, hard = resource.getrlimit(which)
        bound = maximum if hard == resource.RLIM_INFINITY else min(hard, maximum)
        resource.setrlimit(which, (bound, bound))


def main():
    ensure(sys.argv[1:] in ([], ["--history-only"]), "invalid_worker_arguments")
    ensure(os.getuid() == os.geteuid() == os.getgid() == os.getegid() == 1002
           and set(os.getgroups()) <= {1002}, "worker_identity")
    ensure(Path(__file__).absolute() == RELEASE/"worker.py" and trusted_release(), "untrusted_release")
    history = sys.argv[1:] == ["--history-only"]
    if history:
        try:
            WINDOW.lstat()
        except FileNotFoundError:
            # Owner can qualify the real sudo path before publishing any authority
            # to access the provider. A backend RPC session refuses this diagnostic.
            print(json.dumps({"mode":"unarmed-history-preflight", "uid":os.getuid(), "gid":os.getgid(),
                              "groups":os.getgroups(), "stdin_tty":os.isatty(0), "stdout_tty":os.isatty(1)}))
            return 0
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
        campaign = open_campaign(parent, custody, history)
        packet = Packet()
        sys.path.insert(0, str(RELEASE/"containment"))
        from layout import build_layout
        from origin_gate import OriginGate
        apply_limits()
        with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="jarvis-codex-") as tmp:
            base = Path(tmp)
            repo = base / "fixture"
            repo.mkdir(mode=0o700)
            gate = None if history else OriginGate(base / "gate")
            try:
                argv = build_layout(packet, repo, campaign, WINDOW, None if history else custody/"auth.json")
                return subprocess.run(argv, env=SAFE_ENV, cwd="/", stderr=subprocess.DEVNULL, timeout=125).returncode
            finally:
                if gate is not None:
                    gate.close()
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(78)
