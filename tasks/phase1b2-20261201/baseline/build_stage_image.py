"""Generate deterministic staging-only source/dependency tar on the qualified Nexus workstation."""
import gzip
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile

WT=Path("/mnt/nexus-archive/shared/audits/JARVIS-Phase-1B-t3u227_k/worktree")
COMMIT="92f3e81ed4a94012b3c3c02ffddbaced2d64d37f"
DEPS=Path("/home/nexus/.local/share/jarvis-gate6l-offline/bundle-r1/work/mixed-env-r2/lib/python3.14/site-packages")
MODULES=("pydantic","pydantic_core","pydantic_settings","annotated_types","typing_inspection","typing_extensions.py","dotenv","yaml")


def main(output):
    files={}
    def git(*args):
        return subprocess.check_output(["git","-C",str(WT),*args])
    for name in git("ls-tree","-r","--name-only",COMMIT,"app").decode().splitlines():
        files["src/"+name]=git("show",COMMIT+":"+name)
    files["src/config.yaml"]=git("show",COMMIT+":config.yaml.example")
    for name in MODULES:
        root=DEPS/name
        if not root.exists() or root.is_symlink():raise ValueError("missing qualified dependency")
        for f in sorted(root.rglob("*")) if root.is_dir() else [root]:
            if f.is_file() and f.suffix in (".py",".so") and not f.is_symlink():
                files["deps/"+f.relative_to(DEPS).as_posix()]=f.read_bytes()
    for name in ("issuer.py","canary.py","settings.json"):
        files["staging/"+name]=(Path(__file__).resolve().parent/"staging"/name).read_bytes()
    with output.open("xb") as raw, gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0) as gz:
        with tarfile.open(fileobj=gz,mode="w|",format=tarfile.GNU_FORMAT) as tar:
            for name,data in sorted(files.items()):
                info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o444
                tar.addfile(info,io.BytesIO(data))


if __name__=="__main__":
    os.umask(0o077)
    main(Path(sys.argv[1]))
