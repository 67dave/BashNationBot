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
        "BashNation-Core-Preservation-v2.2-rc1.zip": "5bc7ea34ba804e392405d60ae14cfaba182116b2ab0f8898e83c5ca9d0ec9efc",
        "BashNation-Core-Consumer-Handoffs-2026-12-18.zip": "5576378b9942bc55c52af35c41b3ef1d36c000ff5d6d5df78e152d75a25d096d",
        "BashNation-Core-Competitive-Events-v1.1-perfect-stage.zip": "7503530c6380ebe7728baf882f7ad4493783f49ca231d465af67c8b4835aec50",
    }
    for filename, expected in packages.items():
        target=source/"releases"/filename
        original=target if target.is_file() else Path("/root")/filename
        if not original.is_file() or original.is_symlink() or digest(original)!=expected:
            raise ValueError("Missing or changed release "+filename)
        if original!=target:shutil.copyfile(original,target)
    handoff=source/"handoffs"/"2026-12-18-ledger"
    handoff.mkdir(parents=True)
    for name in ("README.md","MILESTONE.md","INFRA-APPROVAL.md","update_docs.py","update-docs.sh"):
        shutil.copyfile(HERE/name,handoff/name)
    # Capture socket unit status, not an uninstantiated service template.
    install=source/"install-continuity.sh"
    content=install.read_text()
    anchor="bnsn-player-war-discord.socket bnsn-player-war-discord@.service"
    if content.count(anchor)!=1:raise ValueError("Unexpected capture unit list")
    content=content.replace(anchor,"bnsn-player-war-discord.socket")
    anchor="/etc/systemd/system/bnsn-core-players.timer; do"
    if content.count(anchor)!=1:raise ValueError("Unexpected capture hash list")
    content=content.replace(anchor,"/etc/systemd/system/bnsn-core-players.timer /etc/systemd/system/bnsn-player-war-discord.socket /etc/systemd/system/bnsn-player-war-discord@.service /usr/local/bin/bash-nation-save; do")
    install.write_text(content)
    subprocess.run(["bash","-n",str(install)],check=True)
    note="""## Successor update — December 18, 2026 — Competitive Event Ledger

Read the latest CURRENT-STATUS.md and BACKLOG.md addenda. GIT-002 v2.2 accepted and v1.1 ledger staging accepted; v1.2 persistent private shadow is a candidate, not a production installation. Review handoffs/2026-12-18-ledger. Do not reinstall completed releases. Discord scoped pilot has been installed; existing bot still live. No new publication/notification permissions. Coordinate infrastructure approval for private shadow only.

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
