"""Run the local application integration fixture and print its verified receipt."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deps", type=Path, default=os.environ.get("JARVIS_OFFLINE_DEPS") or sysconfig.get_path("purelib"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    inputs = [(root / "app", "/source/app"), (root / "config.yaml.example", "/source/config.yaml.example"),
              (root / "config.yaml.example", "/source/config.yaml"),
              (root / "tests/test_local_application.py", "/fixture.py"), (Path(__file__), "/demo.py")]
    if not args.deps.is_dir() or any(p.is_symlink() or not p.exists() for p, _ in inputs):
        parser.error("supply the installed Linux development site-packages and a complete source checkout")
    if any(p.is_symlink() for p in (root / "app").rglob("*")):
        parser.error("the source mount must be free of symbolic links")
    cmd = ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
           "--symlink", "usr/lib64", "/lib64", "--ro-bind", str(args.deps.resolve()), "/deps"]
    for source, target in inputs:
        cmd.extend(("--ro-bind", str(source.resolve()), target))
    cmd += ["--size", "67108864", "--tmpfs", "/scratch", "--dir", "/scratch/home", "--dir", "/scratch/tmp",
            "--dev", "/dev", "--proc", "/proc", "--chdir", "/scratch", "--clearenv",
            "--setenv", "HOME", "/scratch/home", "--setenv", "TMPDIR", "/scratch/tmp",
            "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "OPENBLAS_NUM_THREADS", "1",
            "--setenv", "PYTHONPATH", "/deps:/source:/", "/usr/bin/python3.14", "-B", "/demo.py"]
    return subprocess.run(cmd, env={"PATH": "/usr/bin:/bin"}, timeout=45).returncode


if __name__ == "__main__":
    if Path(__file__) == Path("/demo.py") and Path("/fixture.py").is_file():
        from fixture import demonstrate
        from app.agent.local_dev import initialize
        os.umask(0o077)
        state = Path("/scratch/local")
        initialize(state)
        print(json.dumps(demonstrate(state), indent=2))
    else:
        sys.exit(main())
