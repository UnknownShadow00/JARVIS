#!/usr/bin/env bash
set -euo pipefail
umask 077
P=$(cd -- "$(dirname -- "$0")" && pwd)
WT=/mnt/nexus-archive/shared/audits/JARVIS-Phase-1B-t3u227_k/worktree
D=$(mktemp -d /mnt/nexus-archive/shared/audits/JARVIS-Phase-1B1-Recheck-XXXXXXXX)
test "$(git -C "$WT" rev-parse HEAD)" = 92f3e81ed4a94012b3c3c02ffddbaced2d64d37f
test -z "$(git -C "$WT" status --porcelain)"
cd "$D"
/usr/bin/python3.14 -IB "$P/build_stage_image.py" image.tgz
echo '48ed5cc00bd8ca6d31d393a44dcf15373cdc47e36d1a7ad224ce330acc90c5df  image.tgz' | sha256sum -c -
mkdir image
tar -xzf image.tgz -C image
/usr/bin/python3.14 -IB - "$P" <<'PY'
from pathlib import Path
import sys,zipfile
p=Path(sys.argv[1])
with zipfile.ZipFile("input.zip","x") as z:
    for folder in ("policy","worker"):
        for item in (p/folder).rglob("*"):
            if item.is_file():z.write(item,item.relative_to(p))
PY
install -m 0500 "$P/tests/sudo_shim.py" shim
cage=(/usr/bin/bwrap --unshare-all --uid 0 --gid 0 --hostname nexus-services --die-with-parent --new-session
      --cap-drop ALL --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64
      --dir /opt --dir /etc --dir /qa-marker --dev /dev --proc /proc --tmpfs /tmp --ro-bind "$P" /pack
      --ro-bind "$D/image" /image --ro-bind "$D/input.zip" /input.zip --clearenv --setenv PATH /usr/sbin:/usr/bin:/bin
      --setenv HOME /tmp --chdir /tmp)
"${cage[@]}" --ro-bind /usr/lib/cargo/bin/visudo /etc/alternatives/visudo /usr/bin/python3.14 -IB /pack/tests/install_cage.py > installer.json
"${cage[@]}" /usr/bin/python3.14 -IB /pack/tests/control_cage.py > owner-controls.json
"${cage[@]}" --ro-bind "$D/shim" /etc/alternatives/sudo --ro-bind "$WT/qualification/phase1b/peer.py" /peer.py /usr/bin/python3.14 -IB /pack/tests/fixed_launch_cage.py > fixed-launch.json
/usr/bin/python3.14 -IB "$P/tests/policy_checks.py" > policy.json
/usr/bin/python3.14 -IB "$P/tests/worker_layout.py" > worker-layout.json
/usr/bin/python3.14 -IB "$WT/qualification/phase1b/rehearse.py" > backend-offline.json 2> backend.stderr
/usr/bin/python3.14 -IB "$WT/qualification/phase1b/runtime_rehearsal.py" > native-offline.json
A='/opt/apps/IT TRAINING PROJECT CODE/projects/JARVIS-v2-local-application'
mkdir aurora
git -C "$A" archive 5db098ba2460c5228000294e73ddc70cc4617cf9:frontend/electron | tar -x -C aurora
mkdir -p aurora/node_modules/ws
nodecage=(/usr/bin/bwrap --unshare-all --die-with-parent --new-session --cap-drop ALL --ro-bind /usr /usr
          --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 --ro-bind "$D/aurora" /src
          --ro-bind "$A/frontend/electron/node_modules/ws" /src/node_modules/ws --dev /dev --proc /proc --tmpfs /tmp
          --clearenv --setenv PATH /usr/bin:/bin --setenv HOME /tmp --chdir /src)
"${nodecage[@]}" /usr/bin/node --test security.test.cjs dashboard.test.cjs > aurora.tap
/usr/bin/python3.14 -IB - <<'PY'
import json
from pathlib import Path
assert all(json.loads(p.read_bytes())["status"]=="PASS" for p in Path(".").glob("*.json"))
print("Offline receipts passed in",Path.cwd())
PY
