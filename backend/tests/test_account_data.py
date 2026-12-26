"""Deleting everything stored for an account, and what one account may use."""
from concurrent.futures import ThreadPoolExecutor
import os
import sqlite3
from unittest.mock import patch

from backend.app.services import business, catalog, discovery, owners
from backend.tests import test_accounts, test_apps


class AccountData(test_apps.TestCase):
    setUp=test_apps.Apps.setUp
    generate=test_apps.Apps.generate
    rows=test_apps.Apps.rows
    client=test_accounts.Accounts.client
    delete="/api/account?confirmed=true"

    def settings(self,**values):
        change=patch.dict(os.environ,{"SHEETFORGE_"+k:str(v) for k,v in values.items()})
        change.start()
        self.addCleanup(change.stop)

    def send(self,path="/api/workbooks/analyze",client=None,**data):
        return (client or self.c).post(path,files={"file":("a.xlsx",self.book)},data=data)

    def user(self):
        with owners.store() as db:
            return db.execute("SELECT user_id FROM apps").fetchone()[0]

    def test_delete_everything(self):
        self.generate()
        self.generate()
        user=self.user()
        other=self.client("autre@exemple.fr")
        r=self.send("/api/apps/generate",other,blueprint=test_apps.json.dumps(self.plan))
        self.assertEqual(r.status_code,200)
        self.send()
        owners.take_call(user,50,200)
        owners.take_call(user,50,200)
        self.assertEqual(self.c.delete("/api/account").status_code,409)
        self.assertEqual(len(list(self.root.iterdir())),3)

        self.assertEqual(self.c.delete(self.delete).json(),{"deleted":True,"apps":2})
        self.assertEqual(self.c.get(self.url+"mine").json(),[])
        self.assertEqual(self.c.get(self.url+"current").status_code,404)
        with owners.store() as db:
            for table in ("apps","uses","ai_calls"):
                self.assertFalse(db.execute(f"SELECT 1 FROM {table} WHERE user_id=?",(user,)).fetchone(),table)
        # The shared AI limit does not rise, and nobody else is affected.
        self.assertEqual((owners.all_calls_today(),owners.calls_today(user)),(2,0))
        self.assertEqual(len(list(self.root.iterdir())),1)
        self.assertEqual(other.get(self.url+"current",headers={"X-App-Key":r.json()["key"]}).status_code,200)
        for cache in (business,catalog,discovery):
            self.assertFalse(cache._cache)
        # Safe to repeat after an interruption.
        self.assertEqual(self.c.delete(self.delete).json(),{"deleted":True,"apps":0})

    def test_interrupted_deletion(self):
        self.generate()
        self.generate()
        with patch("pathlib.Path.unlink",side_effect=PermissionError):
            self.assertEqual(self.c.delete(self.delete).status_code,503)
        # The app stays listed, so that a second try finds it, but its content is already gone.
        self.assertEqual(len(self.c.get(self.url+"mine").json()),2)
        counts=[]
        for path in self.root.iterdir():
            db=sqlite3.connect(path)
            counts.append(db.execute("SELECT COUNT(*) FROM records").fetchone()[0])
            db.close()
        self.assertEqual(sorted(counts)[0],0)
        self.assertEqual(self.c.delete(self.delete).status_code,200)
        self.assertFalse(list(self.root.iterdir()))

    def test_missing_file(self):
        self.generate()
        next(self.root.iterdir()).unlink()
        self.assertEqual(self.c.delete(self.delete).json()["apps"],1)
        self.assertEqual(self.c.get(self.url+"mine").json(),[])

    def test_apps_limit(self):
        self.settings(APPS_LIMIT=2)
        self.generate()
        self.generate()
        self.assertIn("2 applications",self.generate(409)["detail"])
        self.generate(409,preview=True)
        self.assertEqual(len(list(self.root.iterdir())),2)
        self.assertEqual(self.c.get("/api/account").json()["apps"],{"used":2,"limit":2})
        self.assertEqual(self.send("/api/apps/generate",self.client("autre@exemple.fr")).status_code,200)
        self.c.delete(self.url+"current?confirmed=true")
        self.generate()

    def test_apps_limit_when_simultaneous(self):
        self.settings(APPS_LIMIT=2)
        # Both requests passed the first check: the last one decides, and leaves no file.
        with patch("backend.app.services.limits.room_for_app"):
            self.generate()
            self.generate()
            self.generate(409)
        self.assertEqual(len(list(self.root.iterdir())),2)
        with ThreadPoolExecutor(8) as pool:
            added=list(pool.map(lambda i:owners.attach_app(str(i),"compte","Titre",3),range(12)))
        self.assertEqual(sum(added),3)

    def test_imports_limit(self):
        self.settings(IMPORTS_DAILY_LIMIT=2)
        self.assertEqual([self.send().status_code for _ in range(3)],[200,200,429])
        r=self.send()
        self.assertIn("2 analyses",r.json()["detail"])
        self.assertTrue(0<int(r.headers["Retry-After"])<=86400)
        self.assertEqual(self.c.get("/api/account").json()["imports"],{"used":2,"limit":2})
        # Questions still work, and so do other accounts and the next day.
        self.assertEqual(self.send("/api/agent/query",message="Somme de Energie",worksheet="Mesures").status_code,200)
        self.assertEqual(self.send(client=self.client("autre@exemple.fr")).status_code,200)
        with patch("backend.app.services.owners.today",return_value="2999-01-01"):
            self.assertEqual(self.send().status_code,200)

    def test_minute_limit(self):
        self.settings(REQUESTS_PER_MINUTE=3)
        with patch("backend.app.services.limits.time.time",return_value=600.0) as clock:
            codes=[self.send().status_code,self.send("/api/agent/query",message="Somme de Energie",worksheet="Mesures").status_code,
                   self.send("/api/apps/generate").status_code]
            self.assertEqual(codes,[200]*3)
            for path in ("/api/workbooks/analyze","/api/workbooks/prepare","/api/workbooks/simulate","/api/agent/discover",
                         "/api/agent/query","/api/agent/workbook","/api/apps/generate"):
                with self.subTest(path):
                    self.assertEqual(self.send(path).status_code,429)
            # Reading an app or the account is not concerned.
            self.assertEqual(self.c.get("/api/account").status_code,200)
            clock.return_value=660.0
            self.assertEqual(self.send().status_code,200)

    def test_count_is_exact(self):
        with ThreadPoolExecutor(8) as pool:
            taken=list(pool.map(lambda _:owners.take_use("compte","import","jour",5),range(30)))
        self.assertEqual(sum(taken),5)
        self.assertFalse(owners.take_use("compte","import","jour",0))
        self.assertTrue(owners.take_use("compte","import","demain",5))
        self.assertEqual(owners.uses("compte","import","demain"),1)
