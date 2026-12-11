"""SQLite online backups: keep the latest seven snapshots; never copy live files."""
import argparse
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

def backup(source, destination, keep=7):
    source=Path(source).resolve()
    if not source.is_file():
        raise FileNotFoundError('演示数据库尚未创建。')
    destination=Path(destination)
    destination.mkdir(parents=True,exist_ok=True)
    filename=destination/f"yanlu-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.sqlite3"
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True,timeout=30)) as src:
        with closing(sqlite3.connect(filename)) as target:
            src.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise RuntimeError('备份完整性校验失败。')
    # Only remove this utility's exact snapshot files within the given backup directory.
    candidates=sorted(destination.glob('yanlu-*.sqlite3'),reverse=True)
    for old in candidates[keep:]:
        if old.resolve().parent==destination.resolve():
            old.unlink()
    print(f'备份完成：{filename.name}',flush=True)
    return filename

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--loop',action='store_true')
    parser.add_argument('--database',default=os.environ.get('YANLU_DATABASE','instance/yanlu.sqlite3'))
    parser.add_argument('--directory',default=os.environ.get('YANLU_BACKUP_DIR','backups'))
    args=parser.parse_args()
    while True:
        try:
            backup(args.database,args.directory)
        except Exception as error:
            print(f'备份失败：{error}',flush=True)
            if not args.loop:
                raise
        if not args.loop:
            break
        time.sleep(24*3600)
