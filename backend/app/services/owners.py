"""Which account owns which application, and what it has used. Accounts themselves live in Supabase.

Kept in a local SQLite file, or in Supabase when SHEETFORGE_STORAGE=supabase."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import time

from . import cloud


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
        db.execute("CREATE TABLE IF NOT EXISTS uses(user_id TEXT,kind TEXT,slot TEXT,calls INTEGER NOT NULL,PRIMARY KEY(user_id,kind))")
        yield db


def app_owner(key):
    if cloud.enabled():
        return cloud.call("app_owner",key=key)
    with store() as db:
        found=db.execute("SELECT user_id FROM apps WHERE key=?",(key,)).fetchone()
    return found[0] if found else None


def attach_app(key,user_id,title,limit=None):
    """The first owner wins. Return False when someone already owns the app, or when the account has reached the limit."""
    if cloud.enabled():
        # cloud.create stores an app with its owner, so there is never an app to attach.
        return False
    with store() as db:
        return db.execute("INSERT OR IGNORE INTO apps SELECT ?,?,?,? WHERE ? IS NULL OR (SELECT COUNT(*) FROM apps WHERE user_id=?)<?",
                          (key,user_id,title,time.time(),limit,user_id,limit)).rowcount==1


def detach_app(key):
    if cloud.enabled():
        cloud.call("detach_app",key=key)
        return cloud.drop(key)
    with store() as db:
        db.execute("DELETE FROM apps WHERE key=?",(key,))


def rename_app(key,title):
    if cloud.enabled():
        return cloud.call("rename_app",key=key,title=title)
    with store() as db:
        db.execute("UPDATE apps SET title=? WHERE key=?",(title,key))


def user_apps(user_id):
    if cloud.enabled():
        return cloud.call("user_apps",user=str(user_id))
    with store() as db:
        return [dict(key=k,title=t,created=c) for k,t,c in
                db.execute("SELECT key,title,created FROM apps WHERE user_id=? ORDER BY created DESC",(user_id,))]


def forget_user(user_id):
    """Remove every trace of an account. Its AI calls of the day stay counted without its
    identifier, so that deleting an account does not raise the limit shared by all."""
    user_id=str(user_id)
    if cloud.enabled():
        return cloud.call("forget_user",user=user_id)
    with store() as db:
        db.execute("DELETE FROM apps WHERE user_id=?",(user_id,))
        db.execute("DELETE FROM uses WHERE user_id=?",(user_id,))
        db.execute("INSERT INTO ai_calls SELECT '',day,calls FROM ai_calls WHERE user_id=? "
                   "ON CONFLICT(user_id,day) DO UPDATE SET calls=calls+excluded.calls",(user_id,))
        db.execute("DELETE FROM ai_calls WHERE user_id=?",(user_id,))


# --- Requests per account, in the current day or minute ---

def take_use(user_id,kind,slot,limit):
    """Count one use, unless the account has reached the limit for this slot."""
    if limit<1:
        return False
    if cloud.enabled():
        return cloud.call("take_use",user=str(user_id),kind=kind,slot=slot,limit=limit)
    with store() as db:
        # One statement, so simultaneous requests cannot go over the limit.
        return db.execute("INSERT INTO uses VALUES (?,?,?,1) ON CONFLICT(user_id,kind) DO UPDATE SET "
                          "calls=CASE WHEN slot=excluded.slot THEN calls+1 ELSE 1 END,slot=excluded.slot "
                          "WHERE slot<>excluded.slot OR calls<?",(str(user_id),kind,slot,limit)).rowcount==1


def uses(user_id,kind,slot):
    if cloud.enabled():
        return cloud.call("uses",user=str(user_id),kind=kind,slot=slot)
    with store() as db:
        found=db.execute("SELECT calls FROM uses WHERE user_id=? AND kind=? AND slot=?",(str(user_id),kind,slot)).fetchone()
    return found[0] if found else 0


# --- Calls to a hosted model, per account and per UTC day ---

def today():
    return datetime.now(timezone.utc).date().isoformat()


def take_call(user_id,limit,total):
    """Reserve one call before making it. Return its day, or None when the account
    has used its limit or all accounts together have used the total."""
    if limit<1 or total<1:
        return None
    day=today()
    if cloud.enabled():
        return day if cloud.call("take_call",user=str(user_id),day=day,limit=limit,total=total) else None
    with store() as db:
        db.execute("DELETE FROM ai_calls WHERE day<?",(day,))
        # One statement, so simultaneous requests cannot go over the limit.
        taken=db.execute("INSERT INTO ai_calls SELECT ?,?,1 WHERE (SELECT COALESCE(SUM(calls),0) FROM ai_calls WHERE day=?)<? "
                         "ON CONFLICT(user_id,day) DO UPDATE SET calls=calls+1 WHERE calls<?",
                         (str(user_id),day,day,total,limit)).rowcount
    return day if taken==1 else None


def give_back(user_id,day):
    if cloud.enabled():
        return cloud.call("give_back",user=str(user_id),day=day)
    with store() as db:
        db.execute("UPDATE ai_calls SET calls=calls-1 WHERE user_id=? AND day=? AND calls>0",(str(user_id),day))


def calls_today(user_id):
    if cloud.enabled():
        return cloud.call("calls",user=str(user_id),day=today())
    with store() as db:
        found=db.execute("SELECT calls FROM ai_calls WHERE user_id=? AND day=?",(str(user_id),today())).fetchone()
    return found[0] if found else 0


def all_calls_today():
    if cloud.enabled():
        return cloud.call("calls",user=None,day=today())
    with store() as db:
        return db.execute("SELECT COALESCE(SUM(calls),0) FROM ai_calls WHERE day=?",(today(),)).fetchone()[0]
