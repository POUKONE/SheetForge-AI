"""Which account owns which local application. Accounts themselves live in Supabase."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import sqlite3
import time


def store_path():
    return Path(os.environ.get("SHEETFORGE_OWNERS_DB",Path.home()/".sheetforge"/"owners.sqlite3")).resolve()


@contextmanager
def store():
    path=store_path()
    if not path.exists():
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        path.touch(mode=0o600)
    with closing(sqlite3.connect(path,timeout=10)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS apps(key TEXT PRIMARY KEY,user_id TEXT NOT NULL,title TEXT NOT NULL,created REAL NOT NULL)")
        yield db


def app_owner(key):
    with store() as db:
        found=db.execute("SELECT user_id FROM apps WHERE key=?",(key,)).fetchone()
    return found[0] if found else None


def attach_app(key,user_id,title):
    """The first owner wins. Return False when someone already owns the app."""
    with store() as db:
        return db.execute("INSERT OR IGNORE INTO apps VALUES (?,?,?,?)",(key,user_id,title,time.time())).rowcount==1


def detach_app(key):
    with store() as db:
        db.execute("DELETE FROM apps WHERE key=?",(key,))


def user_apps(user_id):
    with store() as db:
        return [dict(key=k,title=t,created=c) for k,t,c in
                db.execute("SELECT key,title,created FROM apps WHERE user_id=? ORDER BY created DESC",(user_id,))]
