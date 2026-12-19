"""Create an updated successor source and append dated evidence to living docs."""
import hashlib, os, shutil, stat, subprocess, tempfile, json, sys, re
from deploy import BASE as SOURCE_BASE, CAND, ADAPT, ZIP_HASH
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
    if len(sys.argv)!=2 or not re.fullmatch("[0-9a-f]{64}",sys.argv[1]):
        raise SystemExit("STOP: Supply verified outer CWL final outcome wrapper ZIP SHA256")
    receipt=json.loads((HERE/"install-receipt.json").read_text())
    if (receipt.get("main_sha256")!=CAND or receipt.get("adapter_sha256")!=ADAPT
        or receipt.get("original_sha256")!=SOURCE_BASE or receipt.get("accepted_stage_sha256")!=ZIP_HASH
        or receipt.get("clan_filter")!="PASS" or receipt.get("interface_version")!="0.19K-E2"
        or receipt.get("january")!="UNKNOWN_UNVERIFIED"
        or digest(Path("/opt/bash-nation-bot/bnsn_intelligence.py"))!=CAND
        or digest(Path("/opt/bash-nation-bot/cwl_season_outcome.py"))!=ADAPT
        or digest(HERE/"rollback/bnsn_intelligence.py")!=SOURCE_BASE):
        raise SystemExit("STOP: accepted installed outcome source/receipt missing or changed")
    subprocess.run(["systemctl","is-active","bnsn-competitive-ledger.timer","bash-nation-github.timer"],check=True)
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
        path.write_text(prepend(path.read_text(), BLOCK.rstrip()+"\n- Installed CWL outcome source and exact rollback checksum verified at documentation preparation; Git preservation verification follows.\n"))
    # Preserve exact previously verified deployment packages, plus current handoffs.
    packages = {
        "BashNation-Core-Website-Readiness-v1.0-stage.zip": "acd6c53ac4cdd40ca3292f3e11d2fd9bd59c5edfb942b98236abb3192502bbdb",
        "BashNation-Core-Website-Readiness-v1.0-stage-r1.zip": ZIP_HASH,
        "BashNation-Core-CWL-Final-Outcome-v1.0-rc1.zip": sys.argv[1],
    }
    for filename, expected in packages.items():
        target=source/"releases"/filename
        original=target if target.is_file() else Path("/root")/filename
        if not original.is_file() or original.is_symlink() or digest(original)!=expected:
            raise ValueError("Missing or changed release "+filename)
        if original!=target:shutil.copyfile(original,target)
    handoff=source/"handoffs"/"2026-12-18-cwl-final-outcome-installed"
    handoff.mkdir(parents=True)
    for name in ("README.md","MILESTONE.md","WEBSITE-HANDOFF.md","record_docs.py","record-docs.sh"):
        shutil.copyfile(HERE/name,handoff/name)
    # Earlier checkpoint installer already captures the competitive ledger and Discord units.
    install=source/"install-continuity.sh"
    content=install.read_text()
    if "bnsn-competitive-ledger.timer" not in content or "/opt/bnsn-competitive-ledger" not in content:
        raise ValueError("Previous checkpoint missing expected v2.3 capture coverage")
    subprocess.run(["bash","-n",str(install)],check=True)
    note="""## Successor update — December 18, 2026 — CWL final outcome interface installed

Read CURRENT-STATUS.md and BACKLOG.md. Core CWL private summary final outcome fields now installed and actual CLI acceptance recorded, no new consumer grants. December final ranks/outcomes verified; January assignments/rules/goals remain unverified. Website consumption and browser verification pending. Archive bridge metadata validated, first genuine reviewed bundle still needed. Family source coverage confirmed, scope-aware leadership projection and direct-read retirement pending. Competitive Event Ledger remains private shadow only. Preserve original stages and wrapper; do not reinstall accepted functionality.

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
    for name in ("CURRENT_STATUS.md","BACKLOG.md","CHANGELOG.md","INTEGRATION_API.md"):
        path=LIVE/name
        if not path.is_file() or path.is_symlink() or path.stat().st_uid!=0:
            raise ValueError("unsafe live documentation "+name)
        # Prepare all original copies before any edits.
        shutil.copy2(path,backup/name)
    for name in ("CURRENT_STATUS.md","BACKLOG.md","CHANGELOG.md","INTEGRATION_API.md"):
        path=LIVE/name
        atomic_write(path,prepend(path.read_text(), BLOCK.rstrip()+"\n- Installed CWL outcome source and exact rollback checksum verified at documentation preparation; Git preservation verification follows.\n"))
    print("DOCS PREPARED — live documentation backed up; original checkpoint unchanged.")
    print("Next: existing preservation workflow, then new verified checkpoint.")

if __name__=="__main__":main()
