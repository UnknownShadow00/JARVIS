"""Owner-reviewed installer. Fixed destinations and digests. No runtime launch."""
import fcntl
import grp
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import socket
import stat
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path("/opt/jarvis-provider")
RELEASE = ROOT/"phase1b"
POLICIES = Path("/etc/sudoers.d")
PIN = {
    "policy/jarvis-phase1b-execute": "98a4ff209809b880b5dda8f4f3b62e924adcb139992d615d3c39f8e244cf9ddd",
    "policy/jarvis-phase1b-history": "be180df388f1cd6f5ef353dd70e52b77d98ff435ca3b1aeac828f81d5ac92332",
    "worker/ca.sha256": "9882b1a812d6787069513465d562a8416d721113c72041922de54f24107cdfd8",
    "worker/containment/binary-pins.json": "980638a4e7faa511f7777f97335cb236cd5bcde8a65d417990be9e7fe6162382",
    "worker/containment/candidate.toml": "2b024fc305b1a209dd7b096e6e84caff96dabb1ab51c0a28e1bd7c4ffe8514ac",
    "worker/containment/layout.py": "5d7ecd943ae19b538a883d688f364592321c51e2a955841d1cf5f821f6f2bad5",
    "worker/containment/model-catalog.json": "a75ad4d48bcfb7984205b547f0f9a71ac16a72b041da39e055b3e02ab95c1047",
    "worker/containment/namespace-argv.json": "c07f5e1688474c3fc2f09446aca8bf3cafdf4f63771ec5a0aa0b31e0789861ec",
    "worker/containment/origin_gate.py": "a42fbc176fcc78c92ac1ee334bdacac5c5b8fca09f5a10389b0e971262776fd7",
    "worker/containment/private_proxy.py": "b0dfa1398444734dca97ba6269a7ca19c45c061e053e967f47f77dcdd244dda0",
    "worker/edge.py": "e3e6862b7dadaab18858b36943384d3471f5d19e897216c6a48f0985e3c6780b",
    "worker/empty-auth.json": "ca3d163bab055381827226140568f3bef7eaac187cebd76878e0b63e9e442356",
    "worker/native.py": "219d7eec067c2181381c0bfe431a92cacb30a73554eb780f6263847c76a0457d",
    "worker/policy.py": "f7d14069807a9f4e9fd795b026fcbd456a8080fb25cce757543a490d69c51f70",
    "worker/schema/AccountUpdatedNotification.json": "8fd6e7673e3066a3a4d23966ca2d8bf18c6f4b488e8efd30e967ff000ff1416c",
    "worker/schema/GetAccountRateLimitsResponse.json": "9c0def7f8ab2396122af939dffbf01b34b8d66082fe4129dd20917bfd4313fdc",
    "worker/schema/GetAccountResponse.json": "588bac1dacbcf8d0676f2c31d9d5750e8baaee5c3062ef820ae4e6ee68687418",
    "worker/worker.py": "fde0f943ef448754fc5a153f96c924e9ab7b2c899cfb198d5142fd8e0aac1367"
}
MODES = ("execute", "history")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def directory(path):
    for part in (*reversed(path.parents), path):
        st = part.lstat()
        check(stat.S_ISDIR(st.st_mode) and st.st_uid == st.st_gid == 0
              and not st.st_mode & 0o022, "unsafe_directory")


def file(path, key, mode):
    st = path.lstat()
    check(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == st.st_gid == 0
          and stat.S_IMODE(st.st_mode) == mode and st.st_size <= 200000, "unsafe_file")
    check(hashlib.sha256(path.read_bytes()).hexdigest() == PIN[key], "hash_mismatch")


def source(keys):
    raw = sys.stdin.buffer.read(4*1024*1024+1)
    check(len(raw) <= 4*1024*1024, "oversize_package")
    result = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        for key in keys:
            check(names.count(key) == 1 and z.getinfo(key).file_size <= 200000, "invalid_member")
            data = z.read(key)
            check(hashlib.sha256(data).hexdigest() == PIN[key], "hash_mismatch")
            result[key] = data
    return result


def write(path, data, mode):
    with path.open("xb") as f:
        f.write(data)
        os.fchmod(f.fileno(), mode)
        f.flush()
        os.fsync(f.fileno())


def absent(path):
    check(not os.path.lexists(path), "destination_exists")


def verify_release(path=RELEASE):
    directory(path)
    keys = {k[7:] for k in PIN if k.startswith("worker/")}
    check({p.relative_to(path).as_posix() for p in path.rglob("*")} == keys | {"containment", "schema"}, "release_inventory")
    for d in (path, path/"containment", path/"schema"):
        directory(d)
        check(stat.S_IMODE(d.stat().st_mode) == 0o555, "release_directory_mode")
    for name in keys:
        file(path/name, "worker/"+name, 0o444)


def install_release():
    values = source([k for k in PIN if k.startswith("worker/")])
    directory(ROOT.parent)
    ROOT.mkdir(mode=0o755, exist_ok=True)
    directory(ROOT)
    absent(RELEASE)
    temp = Path(tempfile.mkdtemp(prefix=".prepare-", dir=ROOT))
    (temp/"containment").mkdir()
    (temp/"schema").mkdir()
    for k,v in values.items():
        write(temp/k[7:], v, 0o444)
    (temp/"containment").chmod(0o555)
    (temp/"schema").chmod(0o555)
    temp.chmod(0o555)
    verify_release(temp)
    absent(RELEASE)
    temp.rename(RELEASE)
    verify_release()


def visudo(*args):
    subprocess.run(["/usr/sbin/visudo", *args], check=True, timeout=8,
                   env={"PATH":"/usr/sbin:/usr/bin:/bin"}, stdin=subprocess.DEVNULL)


def policy(action, mode):
    directory(POLICIES)
    key = "policy/jarvis-phase1b-"+mode
    name = POLICIES/Path(key).name
    retired = POLICIES/("."+name.name+".disabled")
    if action == "disable":
        file(name, key, 0o440)
        absent(retired)
        name.rename(retired)
        visudo("-c")
        return
    absent(retired)
    verify_release()
    check(socket.gethostname().split(".")[0] == "nexus-services", "host_identity")
    stage = pwd.getpwnam("jarvis-backend-stage")
    worker = pwd.getpwnam("codex-jarvis")
    check(stage.pw_uid not in (0,1000,1002) and stage.pw_shell == "/usr/sbin/nologin"
          and stage.pw_dir == "/var/lib/jarvis-phase1b2" and stage.pw_gid not in (0,1000,1002)
          and grp.getgrgid(stage.pw_gid).gr_name == stage.pw_name
          and set(grp.getgrgid(stage.pw_gid).gr_mem) <= {stage.pw_name}
          and all(u.pw_name == stage.pw_name for u in pwd.getpwall() if u.pw_gid == stage.pw_gid)
          and set(os.getgrouplist(stage.pw_name,stage.pw_gid)) == {stage.pw_gid}
          and worker.pw_uid == worker.pw_gid == 1002
          and set(os.getgrouplist(worker.pw_name,1002)) == {1002}, "account_mismatch")
    visudo("-c")
    absent(name)
    data = source([key])[key]
    path = POLICIES/("."+name.name+".pending")
    write(path, data, 0o440)
    file(path,key,0o440)
    visudo("-c","-f",str(path))
    absent(name)
    path.rename(name)
    try:
        visudo("-c")
    except Exception:
        name.rename(path)
        raise


def main(action):
    check(os.getuid() == os.geteuid() == 0 and os.getegid() == 0, "root_required")
    os.umask(0o022)
    directory(Path("/opt"))
    lock = os.open("/opt", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "install-release":
            install_release()
        elif action == "verify-release":
            verify_release()
        elif action == "retire-release":
            verify_release()
            for mode in MODES:
                absent(POLICIES/("jarvis-phase1b-"+mode))
            dest = ROOT/".phase1b-retired-1b2"
            absent(dest)
            RELEASE.rename(dest)
        elif action in {a+"-"+m for a in ("install","disable") for m in MODES}:
            policy(*action.split("-"))
        else:
            raise ValueError("unknown_action")
    finally:
        os.close(lock)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(64)
    main(sys.argv[1])
    print("verified",sys.argv[1])
