"""Private, bounded, immutable local receipts. Caller holds shared execution lock."""
import os, tempfile, stat
from pathlib import Path
import broker as b
MAX_BYTES=32*1024*1024
MAX_FILES=4096
MAX_ENTRY=b.MAX_RESPONSE-1024
HEADROOM=3*MAX_ENTRY

class Receipts:
    def __init__(self,root):
        self.root=Path(root);self.root.mkdir(mode=0o700,exist_ok=True)
        s=self.root.lstat()
        b.require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and s.st_mode&0o077==0,'UNSAFE_RECEIPTS')
    def capacity(self):
        b.require(MAX_FILES>=3 and MAX_BYTES>=HEADROOM,'RECEIPT_CAPACITY')
        count=0;size=0
        for f in self.root.iterdir():
            s=f.lstat()
            b.require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and s.st_mode&0o077==0 and s.st_nlink==1,'UNSAFE_RECEIPTS')
            count+=1;size+=s.st_size
            b.require(count<=MAX_FILES-3 and size<=MAX_BYTES-HEADROOM,'RECEIPT_CAPACITY')
    def put(self,name,value):
        raw=b.encode(value).encode()
        b.require(len(raw)<=MAX_ENTRY,'OUTPUT_BOUNDS')
        with tempfile.NamedTemporaryFile(dir=self.root,delete=False) as f:
            tmp=Path(f.name)
            try:
                f.write(raw);f.flush();os.fsync(f.fileno())
                os.link(tmp,self.root/name)
                tmp.unlink()
                fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY)
                try:os.fsync(fd)
                finally:os.close(fd)
            finally:tmp.unlink(missing_ok=True)
        return value
    def read(self,name):
        fd=os.open(self.root/name,os.O_RDONLY|os.O_NOFOLLOW)
        try:
            s=os.fstat(fd)
            b.require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and s.st_mode&0o077==0 and s.st_nlink==1 and s.st_size<=MAX_ENTRY,'RESULT_RECONCILE')
            with os.fdopen(fd,'rb',closefd=False) as f:raw=f.read(MAX_ENTRY+1)
            b.require(len(raw)<=MAX_ENTRY,'RESULT_RECONCILE')
            return b.decode(raw.decode('utf-8'))
        finally:os.close(fd)
