"""Sauvegarde et restaure les applications gardées dans Supabase.

    python sauvegarde.py                                crée une sauvegarde et la contrôle
    python sauvegarde.py --verifier FICHIER.zip         contrôle une sauvegarde existante
    python sauvegarde.py --restaurer FICHIER.zip        montre ce qui serait restauré
    python sauvegarde.py --restaurer FICHIER.zip --confirmer

La restauration ajoute les applications absentes et ne modifie jamais celles qui existent.
Lit SUPABASE_URL et SUPABASE_SECRET_KEY dans .env. Le fichier créé contient les données
des utilisateurs, sans chiffrement : garde-le en lieu sûr.
"""
import argparse
import base64
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
import zipfile
import zlib

from dotenv import load_dotenv

from backend.app.services import cloud

INDEX="applications.json"
FOLDER=Path.home()/".sheetforge"/"sauvegardes"
RESULTS=dict(added="à restaurer",exists="déjà présente",no_account="compte introuvable")


class BadBackup(Exception):
    pass


def short(key):
    """Names an app without showing its secret link."""
    return sha256(key.encode()).hexdigest()[:12]


def many(n,word):
    return f"{n} {word}"+("s" if n>1 else "")


def inspect(raw,version):
    """Return the number of records, or refuse a damaged app."""
    db=sqlite3.connect(":memory:")
    try:
        db.deserialize(raw)
        if db.execute("PRAGMA integrity_check").fetchone()!=("ok",):
            raise BadBackup("base abîmée")
        config,found=db.execute("SELECT config,version FROM app").fetchone()
        json.loads(config)
        if found!=version:
            raise BadBackup("version incohérente")
        return db.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    except (sqlite3.Error,TypeError,ValueError) as exc:
        raise BadBackup("base illisible") from exc
    finally:
        db.close()


def back_up(folder):
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    path=folder/f"sheetforge-{datetime.now():%Y-%m-%d-%H%M%S}.zip"
    part=path.with_suffix(".part")
    listed=[]
    # "x": never write over a backup.
    with open(part,"xb") as file:
        try:
            os.chmod(part,0o600)
            with zipfile.ZipFile(file,"w",zipfile.ZIP_DEFLATED) as z:
                for app in cloud.call("list_apps"):
                    found=cloud.call("read_app",key=app["key"],known=None)
                    if not found:
                        continue  # Deleted since the list was read.
                    raw=zlib.decompress(base64.b64decode(found["data"]))
                    name=short(app["key"])+".sqlite3"
                    z.writestr(name,raw)
                    listed.append({**app,"version":found["version"],"file":name,"sha256":sha256(raw).hexdigest()})
                z.writestr(INDEX,json.dumps(dict(format=1,created=datetime.now().astimezone().isoformat(),apps=listed),ensure_ascii=False,indent=1))
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            file.close()
            part.unlink(missing_ok=True)
            raise
    try:
        records=sum(n for _,_,n in read(part))
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    part.rename(path)
    return path,len(listed),records


def read(path):
    """Each app with its content and number of records, checked one by one."""
    try:
        with zipfile.ZipFile(path) as z:
            index=json.loads(z.read(INDEX))
            if index["format"]!=1:
                raise BadBackup("Format de sauvegarde inconnu.")
            for app in index["apps"]:
                raw=z.read(app["file"])
                if sha256(raw).hexdigest()!=app["sha256"]:
                    raise BadBackup(f"« {app['title']} » : contenu modifié")
                try:
                    yield app,raw,inspect(raw,app["version"])
                except BadBackup as exc:
                    raise BadBackup(f"« {app['title']} » : {exc}") from exc
    except (OSError,zipfile.BadZipFile,zlib.error,KeyError,TypeError,ValueError) as exc:
        raise BadBackup(f"Sauvegarde illisible ({type(exc).__name__}).") from exc


def restore(path,confirmed,only=None):
    # Everything is checked before the first app is sent.
    for _ in read(path):
        pass
    results=[]
    for app,raw,records in read(path):
        if only and short(app["key"])!=only:
            continue
        data=cloud.text(zlib.compress(raw,6)) if confirmed else ""
        result=cloud.call("restore_app",key=app["key"],user=app["user_id"],email=app["email"],title=app["title"],
                          created=app["created"],version=app["version"],data=data,confirmed=confirmed)
        results.append((app,records,result))
    return results


def main(argv=None):
    parser=argparse.ArgumentParser(description="Sauvegarde les applications gardées dans Supabase.")
    parser.add_argument("--dossier",type=Path,default=FOLDER,help=f"où écrire la sauvegarde ({FOLDER} par défaut)")
    action=parser.add_mutually_exclusive_group()
    action.add_argument("--verifier",type=Path,metavar="FICHIER")
    action.add_argument("--restaurer",type=Path,metavar="FICHIER")
    parser.add_argument("--application",metavar="CODE",help="avec --restaurer : seulement l’application qui porte ce code")
    parser.add_argument("--confirmer",action="store_true",help="avec --restaurer : restaure vraiment")
    args=parser.parse_args(argv)
    if (args.confirmer or args.application) and not args.restaurer:
        parser.error("--confirmer et --application vont avec --restaurer.")
    load_dotenv()
    try:
        if args.verifier:
            found=[(app,n) for app,_,n in read(args.verifier)]
            print(f"Sauvegarde valide · {many(len(found),'application')}, {many(sum(n for _,n in found),'fiche')}.")
        elif args.restaurer:
            results=restore(args.restaurer,args.confirmer,args.application)
            if args.application and not results:
                raise BadBackup("Aucune application ne porte ce code dans la sauvegarde.")
            labels={**RESULTS,"added":"restaurée"} if args.confirmer else RESULTS
            for app,records,result in results:
                print(f"{short(app['key'])}  {labels[result]:<18}  {many(records,'fiche'):>12}  {app['title']}")
            count=sum(r=="added" for _,_,r in results)
            if args.confirmer:
                print(f"{many(count,'application')} {many(count,'restaurée')[len(str(count))+1:]}.")
            else:
                print(f"{many(count,'application')} à restaurer. Rien n’a été modifié.")
                if count:
                    print("Celles que leurs propriétaires ont supprimées depuis la sauvegarde sont dans cette liste. "
                          "Ajoute --application CODE pour n’en choisir qu’une, et --confirmer pour restaurer.")
        else:
            path,apps,records=back_up(args.dossier)
            print(f"Sauvegarde créée et contrôlée · {many(apps,'application')}, {many(records,'fiche')}.\n{path}")
            print("Elle contient les données des utilisateurs, sans chiffrement. Garde une copie hors de cet ordinateur.")
    except BadBackup as exc:
        print(f"Échec : {exc}",file=sys.stderr)
        return 1
    except cloud.StorageUnavailable:
        print("Échec : Supabase n’a pas répondu comme prévu. La cause est indiquée ci-dessus.",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    # The Windows console may not know every character of a title.
    for stream in (sys.stdout,sys.stderr):
        stream.reconfigure(errors="replace")
    sys.exit(main())
