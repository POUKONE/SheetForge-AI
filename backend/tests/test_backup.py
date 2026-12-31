"""Losing the apps, then getting them back from a backup."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zipfile

import sauvegarde
from backend.app.services import cloud, owners
from backend.tests import test_accounts, test_apps
from backend.tests.supabase_double import use_supabase

ME,OTHER,NEW="fondateur@exemple.fr","autre@exemple.fr","00000000-0000-4000-8000-000000000001"


class Backup(test_apps.TestCase):
    generate,rows,write=test_apps.Apps.generate,test_apps.Apps.rows,test_apps.Apps.write
    client=test_accounts.Accounts.client

    def setUp(self):
        test_apps.Apps.setUp(self)
        self.supabase=use_supabase(self)
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder=Path(folder.name)
        # Two accounts, one app each. The first one was changed after its creation.
        self.key=self.generate()["key"]
        self.write(index=0,values=["C03","Évry"])
        self.other=self.client(OTHER)
        self.plan["title"]="Autre"
        self.other.headers["X-App-Key"]=self.other_key=self.other.post(
            self.url+"generate",files={"file":("a.xlsx",self.book)},data={"blueprint":json.dumps(self.plan)}).json()["key"]
        self.me,self.them=owners.app_owner(self.key),owners.app_owner(self.other_key)
        self.supabase.set_accounts((self.me,ME,True),(self.them,OTHER,True))

    def run_script(self,*args,code=0):
        out=StringIO()
        with redirect_stdout(out),redirect_stderr(out),patch("sauvegarde.load_dotenv"):
            self.assertEqual(sauvegarde.main([str(a) for a in args]),code,out.getvalue())
        return out.getvalue()

    def save(self):
        out=self.run_script("--dossier",self.folder)
        path,=self.folder.iterdir()
        self.assertIn(str(path),out)
        return path

    def lose(self,*keys):
        for key in keys or (self.key,self.other_key):
            self.assertTrue(cloud.call("detach_app",key=key))
        cloud._cache.clear()

    def state(self,client):
        return [client.get(self.url+p).json() for p in ("current","rows?index=0","rows?index=1","mine")]

    def test_everything_comes_back(self):
        before=self.state(self.c),self.state(self.other)
        path=self.save()
        self.assertIn("2 applications, 9 fiches",self.run_script("--verifier",path))
        self.lose()
        self.assertEqual(self.c.get(self.url+"current").status_code,404)

        # Shown first, and nothing is written.
        self.assertIn("2 applications à restaurer. Rien",self.run_script("--restaurer",path))
        self.assertEqual(self.c.get(self.url+"mine").json(),[])
        out=self.run_script("--restaurer",path,"--confirmer")
        self.assertIn("2 applications restaurées",out)
        self.assertNotIn(self.key,out)
        self.assertEqual((self.state(self.c),self.state(self.other)),before)
        # Still private, and still editable.
        self.assertEqual(self.other.get(self.url+"current",headers={"X-App-Key":self.key}).status_code,404)
        self.write(index=0,version=2,values=["D04","Lille"])
        self.assertEqual(self.rows(0)["total"],4)

    def test_existing_app_is_never_changed(self):
        path=self.save()
        self.write(index=0,version=2,values=["D04","Lille"])
        self.lose(self.other_key)
        self.assertIn("1 application restaurée",self.run_script("--restaurer",path,"--confirmer"))
        self.assertEqual(self.rows(0)["total"],4)

    def test_only_one_app(self):
        path=self.save()
        self.lose()
        self.run_script("--restaurer",path,"--application",sauvegarde.short(self.key),"--confirmer")
        self.assertEqual(self.rows(0)["total"],3)
        self.assertEqual(self.other.get(self.url+"mine").json(),[])
        self.run_script("--restaurer",path,"--application","inconnu",code=1)

    def test_deleted_account_does_not_come_back(self):
        path=self.save()
        self.lose()
        self.supabase.set_accounts((self.me,ME,True))
        out=self.run_script("--restaurer",path,"--confirmer")
        self.assertIn("compte introuvable",out)
        self.assertIn("1 application restaurée",out)
        self.assertIsNone(owners.app_owner(self.other_key))

    def test_new_supabase_project(self):
        path=self.save()
        self.lose()
        # Same person, new identifier. An address that is not confirmed proves nothing.
        self.supabase.set_accounts((NEW,ME.upper(),False))
        self.assertIn("0 application restaurée",self.run_script("--restaurer",path,"--confirmer"))
        self.supabase.set_accounts((NEW,ME.upper(),True))
        self.assertIn("1 application restaurée",self.run_script("--restaurer",path,"--confirmer"))
        self.assertEqual(owners.app_owner(self.key),NEW)

    def test_damaged_backup_restores_nothing(self):
        path=self.save()
        self.lose()
        with zipfile.ZipFile(path) as z:
            files={n:z.read(n) for n in z.namelist()}
        name=sauvegarde.short(self.other_key)+".sqlite3"
        for content in (files[name][:5000],files[name].replace(b"Nice",b"Nicf")):
            with zipfile.ZipFile(path,"w") as z:
                for n,data in files.items():
                    z.writestr(n,content if n==name else data)
            self.assertIn("contenu modifié",self.run_script("--restaurer",path,"--confirmer",code=1))
        path.write_bytes(b"PK")
        self.run_script("--verifier",path,code=1)
        self.run_script("--verifier",self.folder/"absent.zip",code=1)
        self.assertEqual(self.c.get(self.url+"mine").json(),[])

    def test_interrupted_backup_leaves_no_file(self):
        real=cloud.call
        def cut(name,**args):
            if name=="read_app" and args["key"]==self.other_key:
                raise cloud.StorageUnavailable("coupure")
            return real(name,**args)
        with patch.object(cloud,"call",cut),self.assertLogs("uvicorn.error","WARNING"):
            self.run_script("--dossier",self.folder,code=1)
        self.assertFalse(list(self.folder.iterdir()))
