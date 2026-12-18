"""Create an updated successor source and append dated evidence to living docs."""
import hashlib, os, shutil, stat, subprocess, tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=Path("/root/bashnation-handoff")
LIVE=Path("/opt/bash-nation-bot/docs")
BLOCK=(HERE/"MILESTONE.md").read_text()
MARKER=BLOCK.splitlines()[0]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def prepend(text, block=BLOCK):
    if block.strip() in text:return text
    if MARKER in text:raise ValueError("milestone marker exists with different content")
    lines=text.splitlines(keepends=True)
    if lines and lines[0].startswith("# "):
        return lines[0]+"\n"+block.rstrip()+"\n\n"+''.join(lines[1:]).lstrip("\n")
    return block.rstrip()+"\n\n"+text

def atomic_write(path, text):
    old=path.stat()
    fd,tmp=tempfile.mkstemp(prefix=".core-doc-",dir=path.parent)
    try:
        with os.fdopen(fd,"w") as out:
            out.write(text);out.flush()
            os.fchown(out.fileno(),old.st_uid,old.st_gid)
            os.fchmod(out.fileno(),stat.S_IMODE(old.st_mode))
            os.fsync(out.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    os.umask(0o077)
    if os.geteuid()!=0 or os.uname().nodename.split(".")[0]!="bashnation-production-02":
        raise SystemExit("STOP: authoritative server root only")
    old=Path((BASE/"LATEST.txt").read_text().strip())
    if old.parent!=BASE/"checkpoints" or old.is_symlink() or not old.is_dir():
        raise SystemExit("STOP: unsafe current checkpoint")
    subprocess.run(["sha256sum","-c","SHA256SUMS","--quiet"],cwd=old,check=True)
    source=HERE/"checkpoint-source"
    backup=HERE/"living-doc-backup"
    if source.exists() or backup.exists():raise SystemExit("STOP: documentation preparation already exists; review/retain it")
    source.mkdir(mode=0o700);backup.mkdir(mode=0o700)
    for line in (old/"PACKAGE-SHA256SUMS").read_text().splitlines():
        _,name=line.split("  ",1)
        rel=Path(name)
        if rel.is_absolute() or ".." in rel.parts:raise ValueError("unsafe release member")
        original=old/rel
        if not original.is_file() or original.is_symlink() or not original.resolve().is_relative_to(old):raise ValueError("unsafe source member")
        target=source/rel;target.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(original,target)
    for name in ("CURRENT-STATUS.md","BACKLOG.md"):
        path=source/name
        path.write_text(prepend(path.read_text()))
    note="""## Successor update — December 17, 2026, later milestone

Read the dated addenda at the top of CURRENT-STATUS.md and BACKLOG.md first. GitHub preservation v2.1 and the durable Competitive Event Ledger Ubuntu staging have passed. Do not reinstall or repeat those steps. Next: coordinate authorized Discord historical home-CWL read-only socket (no production cutover), production ledger durability/recovery approval, and January CWL rules readiness. Existing verified collectors and website gateway remain untouched. Earlier procedure below is retained solely for historical context.

"""
    for name in ("START-HERE.md","NEW-CHAT.md","NEXT-OPERATOR.md"):
        path=source/name
        text=path.read_text()
        # Earlier text retained but not an immediate instruction.
        path.write_text(note+"---\n\n## Prior checkpoint instructions (historical)\n\n"+text)
    manifest=[]
    for path in sorted(source.rglob("*")):
        if path.is_file():
            manifest.append(f"{digest(path)}  ./{path.relative_to(source).as_posix()}")
    (source/"SHA256SUMS").write_text("\n".join(manifest)+"\n")
    subprocess.run(["sha256sum","-c","SHA256SUMS","--quiet"],cwd=source,check=True)
    for name in ("CURRENT_STATUS.md","BACKLOG.md","CHANGELOG.md"):
        path=LIVE/name
        if not path.is_file() or path.is_symlink() or path.stat().st_uid!=0:
            raise ValueError("unsafe live documentation "+name)
        # Prepare all original copies before any edits.
        shutil.copy2(path,backup/name)
    for name in ("CURRENT_STATUS.md","BACKLOG.md","CHANGELOG.md"):
        path=LIVE/name
        atomic_write(path,prepend(path.read_text()))
    print("DOCS PREPARED — live documentation backed up; original checkpoint unchanged.")
    print("Next: existing preservation workflow, then new verified checkpoint.")

if __name__=="__main__":main()
