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
    # Preserve exact previously verified deployment packages, plus current handoffs.
    packages = {
        "BashNation-Core-Discord-Player-War-v1.0-rc1.zip": "63786558c3b046ebaffe37a3480360ef1526f394dcbf68c8bf5ac4a337eaa1d1",
        "BashNation-Core-Preservation-v2.1-rc1.zip": "1760068fdd6b7aaa7a40b1dcb83c582ccc298a06f7b739e28753c9e3c0e7f152",
    }
    for filename, expected in packages.items():
        target=source/"releases"/filename
        original=target if target.is_file() else Path("/root")/filename
        if not original.is_file() or original.is_symlink() or digest(original)!=expected:
            raise ValueError("Missing or changed release "+filename)
        if original!=target:shutil.copyfile(original,target)
    handoff=source/"handoffs"/"2026-12-18"
    handoff.mkdir(parents=True)
    for name in ("README.md","MILESTONE.md","DISCORD-HANDOFF.md","WEBSITE-BROADCAST-HANDOFF.md","CONTRACT.md","wire-examples.synthetic.json","recognition-manifest.schema.json","example.synthetic.json","update_docs.py","update-docs.sh"):
        shutil.copyfile(HERE/name,handoff/name)
    # Add the new socket to the read-only capture list, without changing any unit.
    install=source/"install-continuity.sh"
    content=install.read_text()
    anchor="bnsn-player-war.socket bnsn-archive-bridge.socket"
    if content.count(anchor)!=1:raise ValueError("Unexpected capture unit list")
    content=content.replace(anchor,"bnsn-player-war.socket bnsn-player-war-discord.socket bnsn-player-war-discord@.service bnsn-archive-bridge.socket")
    install.write_text(content)
    subprocess.run(["bash","-n",str(install)],check=True)
    note="""## Successor update — December 18, 2026

Read latest dated addenda in CURRENT-STATUS.md and BACKLOG.md. Discord read-only pilot installed and basic security/performance/connection cap accepted. No Discord cutover. Next approved controlled consumer smoke, natural collector-overlap and recovery verification, extend existing Git preservation to two new units and full approved release source, durable Competitive Event Ledger perfect-war recognition plus January CWL, and urgent broadcast intake/recognition. Review handoffs/2026-12-18. Earlier instructions below are historical; do not reinstall or repeat completed steps.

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
