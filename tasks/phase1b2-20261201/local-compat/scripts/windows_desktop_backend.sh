#!/usr/bin/env bash
# Foreground, loopback-only development components for the Windows desktop.
set -euo pipefail
umask 077
repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
assets=${JARVIS_MODEL_ASSETS:-"$HOME/jarvis-smollm2-qualification"}
python=${JARVIS_PYTHON:-"$repo_dir/.venv/bin/python"}
case "${1:-}" in
  model)
    [[ $# == 1 ]] || exit 2
    exec bwrap --unshare-all --share-net --new-session --die-with-parent --cap-drop ALL \
      --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 --symlink usr/bin /bin \
      --ro-bind "$assets/runtime" /ollama --ro-bind "$assets/models/manifests" /models/manifests \
      --ro-bind "$assets/models/blobs" /models/blobs \
      --tmpfs /tmp --dev /dev --proc /proc --dir /tmp/home --chdir /tmp --clearenv \
      --setenv HOME /tmp/home --setenv PATH /usr/bin:/bin --setenv OLLAMA_HOST 127.0.0.1:11539 \
      --setenv OLLAMA_MODELS /models --setenv OLLAMA_NO_CLOUD 1 --setenv OLLAMA_NOPRUNE 1 \
      --setenv OLLAMA_NUM_PARALLEL 1 --setenv OLLAMA_CONTEXT_LENGTH 2048 /ollama/bin/ollama serve
    ;;
  init|serve)
    [[ $# == 2 && $2 == /* && -x $python ]] || { echo 'Supply an absolute development state path and set JARVIS_PYTHON to the qualified interpreter.' >&2; exit 2; }
    state=$2
    cd -- "$repo_dir"
    if [[ $1 == init ]]; then
      JARVIS_CONFIG_PATH="$repo_dir/config.yaml.example" "$python" -B -m app.agent.local_dev init "$state"
      "$python" -I -B - "$state/config.yaml" <<'PY'
from pathlib import Path
import sys
import yaml
p = Path(sys.argv[1])
cfg = yaml.safe_load(p.read_bytes())
tag = "smollm2:135m-instruct-q3_K_S"
cfg["models"].update(main=tag, coder=tag, router=tag, ollama_base_url="http://127.0.0.1:11539")
tmp = p.with_suffix(".new")
with tmp.open("x") as f:
    yaml.safe_dump(cfg, f)
tmp.replace(p)
PY
      exit
    fi
    if [[ -z ${JARVIS_API_TOKEN:-} ]]; then
      read -rs -p 'Development API bearer: ' JARVIS_API_TOKEN
      echo >&2
    fi
    export JARVIS_API_TOKEN JARVIS_CONFIG_PATH="$state/config.yaml" JARVIS_OLLAMA_BASE_URL=http://127.0.0.1:11539
    export PYTHONPATH="$repo_dir"
    cd -- "$state"
    exec "$python" -B -m app.agent.local_dev serve "$state" --port 18080 --enable-observations
    ;;
  *) echo 'Usage: windows_desktop_backend.sh model | init /new/private/state | serve /private/state' >&2; exit 2 ;;
esac
