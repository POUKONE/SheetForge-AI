"""Apps, owners and counters kept in Supabase when SHEETFORGE_STORAGE=supabase.

Each app is one compressed SQLite snapshot. It is opened in memory, so nothing has to
survive on the disk of the server. The functions called here are in docs/supabase_storage.sql.
"""
import base64
from collections import OrderedDict
import logging
import os
import sqlite3
from threading import Lock
import zlib

import requests

log=logging.getLogger("uvicorn.error")
http=requests.Session()
CACHE_BYTES=24_000_000
MAX_SNAPSHOT=10_000_000
_cache=OrderedDict()
_lock=Lock()


class StorageUnavailable(Exception):
    """The message is written for the user. The cause goes to the log of the server."""

    def __init__(self,cause):
        log.warning("Stockage indisponible. %s",cause)
        super().__init__("Le stockage des applications est indisponible pour le moment. Réessaie dans un instant.")


class TooLarge(Exception):
    """The message is written for the user."""


def enabled():
    value=os.environ.get("SHEETFORGE_STORAGE","").strip().lower() or "local"
    if value not in ("local","supabase"):
        # A typing error must not silently change where the data goes.
        raise StorageUnavailable("Réglage SHEETFORGE_STORAGE inconnu. Valeurs possibles : local ou supabase.")
    return value=="supabase"


def call(name,**args):
    url=os.environ.get("SUPABASE_URL","").strip().rstrip("/")
    key=os.environ.get("SUPABASE_SECRET_KEY","").strip()
    if not url.startswith("https://") or not key.startswith("sb_secret_"):
        raise StorageUnavailable("Renseigne SUPABASE_URL et SUPABASE_SECRET_KEY (clé sb_secret_…).")
    try:
        r=http.post(f"{url}/rest/v1/rpc/sheetforge_{name}",headers={"apikey":key},
                    json={"p_"+k:v for k,v in args.items()},timeout=(5,30),allow_redirects=False)
        if r.status_code==200:
            return r.json()
    except (requests.RequestException,ValueError) as exc:
        # Only the type: the text of the error can contain the address or the content.
        raise StorageUnavailable(f"{name} : {type(exc).__name__}.") from None
    hint={401:" Vérifie SUPABASE_SECRET_KEY.",403:" Vérifie SUPABASE_SECRET_KEY.",
          404:" Exécute docs/supabase_storage.sql dans Supabase."}.get(r.status_code,"")
    raise StorageUnavailable(f"{name} : HTTP {r.status_code}.{hint}")


# --- Snapshots ---

def pack(db):
    data=zlib.compress(db.serialize(),6)
    if len(data)>MAX_SNAPSHOT:
        raise TooLarge("Cette application est trop volumineuse. Retire des colonnes ou des feuilles.")
    return data


def unpack(data):
    db=sqlite3.connect(":memory:")
    try:
        db.deserialize(zlib.decompress(data))
        # Deleted values are overwritten, so they do not stay in the next snapshot.
        db.execute("PRAGMA secure_delete=ON")
    except (sqlite3.Error,zlib.error):
        db.close()
        raise StorageUnavailable("Instantané illisible.") from None
    return db


def text(data):
    return base64.b64encode(data).decode()


def remember(key,version,data):
    with _lock:
        _cache.pop(key,None)
        _cache[key]=version,data
        while sum(len(d) for _,d in _cache.values())>CACHE_BYTES:
            _cache.popitem(last=False)


def drop(key):
    with _lock:
        _cache.pop(key,None)


def load(key):
    """Version and snapshot, or None. Supabase is always asked for the current version."""
    with _lock:
        known=_cache.get(key)
    found=call("read_app",key=key,known=known[0] if known else None)
    if not found:
        drop(key)
        return None
    if found["data"] is None:
        return known
    data=base64.b64decode(found["data"])
    remember(key,found["version"],data)
    return found["version"],data


def save(key,old,new,db):
    """Return False when the app was changed or deleted elsewhere since it was read."""
    data=pack(db)
    if not call("save_app",key=key,old=old,new=new,data=text(data)):
        return False
    remember(key,new,data)
    return True


def create(key,user_id,title,limit,db):
    """The app and its owner are stored together, or not at all."""
    return call("attach_app",key=key,user=str(user_id),title=title,limit=limit,version=1,data=text(pack(db)))
