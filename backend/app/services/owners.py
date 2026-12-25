"""Which account owns which local application. Accounts themselves live in Supabase."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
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
        db.execute("CREATE TABLE IF NOT EXISTS ai_calls(user_id TEXT,day TEXT,calls INTEGER NOT NULL,PRIMARY KEY(user_id,day))")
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


# --- Calls to a hosted model, per account and per UTC day ---

def today():
    return datetime.now(timezone.utc).date().isoformat()


def take_call(user_id,limit,total):
    """Reserve one call before making it. Return its day, or None when the account
    has used its limit or all accounts together have used the total."""
    if limit<1 or total<1:
        return None
    day=today()
    with store() as db:
        db.execute("DELETE FROM ai_calls WHERE day<?",(day,))
        # One statement, so simultaneous requests cannot go over the limit.
        taken=db.execute("INSERT INTO ai_calls SELECT ?,?,1 WHERE (SELECT COALESCE(SUM(calls),0) FROM ai_calls WHERE day=?)<? "
                         "ON CONFLICT(user_id,day) DO UPDATE SET calls=calls+1 WHERE calls<?",
                         (str(user_id),day,day,total,limit)).rowcount
    return day if taken==1 else None


def give_back(user_id,day):
    with store() as db:
        db.execute("UPDATE ai_calls SET calls=calls-1 WHERE user_id=? AND day=? AND calls>0",(str(user_id),day))


def calls_today(user_id):
    with store() as db:
        found=db.execute("SELECT calls FROM ai_calls WHERE user_id=? AND day=?",(str(user_id),today())).fetchone()
    return found[0] if found else 0


def all_calls_today():
    with store() as db:
        return db.execute("SELECT COALESCE(SUM(calls),0) FROM ai_calls WHERE day=?",(today(),)).fetchone()[0]
