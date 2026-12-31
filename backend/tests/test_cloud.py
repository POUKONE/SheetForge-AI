"""The apps kept in Supabase behave like the local ones, and leave nothing on the server."""
from concurrent.futures import ThreadPoolExecutor
import os
from unittest.mock import patch

import requests

from backend.app.services import cloud, owners
from backend.tests import test_account_data, test_accounts, test_apps
from backend.tests.supabase_double import Answer, SECRET, use_supabase


class InCloud:
    def setUp(self):
        test_apps.Apps.setUp(self)
        self.supabase=use_supabase(self)

    def tearDown(self):
        # Neither an app nor an owner is written on the server.
        self.assertFalse(list(self.root.iterdir()))
        self.assertFalse(owners.store_path().exists())


class CloudApps(InCloud,test_apps.Apps):
    """Every test of the local apps, with the apps in Supabase."""


class CloudAccounts(InCloud,test_accounts.Accounts):
    # An app and its owner are stored together: no app without an owner to claim.
    test_claim_older_app_once=None


class CloudAccountData(InCloud,test_apps.TestCase):
    base=test_account_data.AccountData
    generate,rows,client=base.generate,base.rows,base.client
    settings,send,delete=base.settings,base.send,base.delete
    test_imports_limit=base.test_imports_limit
    test_minute_limit=base.test_minute_limit
    test_count_is_exact=base.test_count_is_exact

    def test_delete_everything(self):
        first=self.generate()["key"]
        self.generate()
        user=owners.app_owner(first)
        other=self.client("autre@exemple.fr")
        key=self.send("/api/apps/generate",other,blueprint=test_apps.json.dumps(self.plan)).json()["key"]
        self.send()
        owners.take_call(user,50,200)
        owners.take_call(user,50,200)
        self.assertEqual(self.c.delete(self.delete).json(),{"deleted":True,"apps":2})
        self.assertEqual(self.c.get("/api/apps/mine").json(),[])
        self.assertEqual(self.c.get("/api/apps/current").status_code,404)
        self.assertEqual(owners.uses(user,"import",owners.today()),0)
        self.assertEqual((owners.all_calls_today(),owners.calls_today(user)),(2,0))
        self.assertEqual(other.get("/api/apps/current",headers={"X-App-Key":key}).status_code,200)
        self.assertEqual(self.c.delete(self.delete).json(),{"deleted":True,"apps":0})

    def test_apps_limit(self):
        self.settings(APPS_LIMIT=2)
        self.generate()
        self.generate()
        # The first check passed: the last one, in the database, decides.
        with patch("backend.app.services.limits.room_for_app"):
            self.assertIn("2 applications",self.generate(409)["detail"])
        self.assertEqual(self.c.get("/api/account").json()["apps"],{"used":2,"limit":2})
        self.c.delete("/api/apps/current?confirmed=true")
        self.generate()

    def test_ai_calls(self):
        with ThreadPoolExecutor(8) as pool:
            taken=list(pool.map(lambda i:owners.take_call(f"compte{i%4}",5,7),range(40)))
        self.assertEqual((sum(map(bool,taken)),owners.all_calls_today()),(7,7))
        user=next(f"compte{i%4}" for i,x in enumerate(taken) if x)
        owners.give_back(user,owners.today())
        self.assertTrue(owners.take_call("nouveau",5,7))
        self.assertIsNone(owners.take_call("encore",5,7))
        self.assertIsNone(owners.take_call("encore",0,7))
        with patch("backend.app.services.owners.today",return_value="2999-01-01"):
            self.assertEqual([bool(owners.take_call("encore",2,7)) for _ in range(3)],[True,True,False])


class Snapshots(InCloud,test_apps.TestCase):
    generate,rows,write=test_apps.Apps.generate,test_apps.Apps.rows,test_apps.Apps.write

    def key(self):
        return self.c.headers["X-App-Key"]

    def test_survives_a_restart(self):
        self.generate()
        self.write(index=0,values=["C03","Lyon"])
        cloud._cache.clear()
        self.assertEqual([x["values"][1] for x in self.rows(0)["rows"]],["Paris","Nice","Lyon"])

    def test_sent_again_only_after_a_change(self):
        self.generate()
        version,data=cloud.load(self.key())
        with patch.object(cloud,"remember",side_effect=AssertionError("téléchargé deux fois")):
            self.assertEqual(cloud.load(self.key()),(version,data))
        self.write(index=0,values=["C03","Lyon"])
        self.assertEqual(cloud.load(self.key())[0],version+1)

    def test_changed_by_another_server(self):
        self.generate()
        read=cloud.load
        def late(key):
            found=read(key)
            with cloud.unpack(found[1]) as db:
                db.execute("UPDATE app SET version=2")
            cloud.save(key,1,2,db)
            db.close()
            return found
        with patch.object(cloud,"load",late):
            self.assertIn("Recharge",self.write(409,index=0,values=["C03","Lyon"])["detail"])
        # The other change is kept, and this one is not half applied.
        self.assertEqual((self.rows(0)["total"],self.rows(0)["version"]),(2,2))

    def test_deleted_by_another_server(self):
        self.generate()
        cloud.call("detach_app",key=self.key())
        self.assertEqual(self.c.get(self.url+"current").status_code,404)
        self.assertNotIn(self.key(),cloud._cache)

    def test_refused_change_is_not_saved(self):
        self.generate()
        self.supabase.requests.clear()
        self.write(422)
        self.assertNotIn("save_app",self.supabase.requests)
        self.assertEqual(self.rows()["version"],1)

    def test_deleted_record_leaves_the_snapshot(self):
        self.generate()
        self.write(index=0,values=["C03","Villeneuve-Secrète"])
        db=cloud.unpack(cloud.load(self.key())[1])
        self.assertIn("Villeneuve-Secrète".encode(),db.serialize())
        db.close()
        self.write(index=0,version=2,action="delete",id=5,values=[])
        db=cloud.unpack(cloud.load(self.key())[1])
        for trace in ("Villeneuve-Secrète","villeneuve"):
            self.assertNotIn(trace.encode(),db.serialize())
        db.close()

    def test_too_large(self):
        with patch.object(cloud,"MAX_SNAPSHOT",100):
            self.generate(413)
        self.assertEqual(self.c.get(self.url+"mine").json(),[])

    def test_memory_is_bounded(self):
        with patch.object(cloud,"CACHE_BYTES",10):
            for key in "abc":
                cloud.remember(key,1,b"12345")
        self.assertEqual(list(cloud._cache),["b","c"])

    def test_unavailable(self):
        self.generate()
        def broken(*_,**__):
            raise requests.ConnectionError("https://adresse-privee")
        for post in (broken,lambda *_,**__:Answer(500),lambda *_,**__:Answer(404)):
            with patch.object(cloud.http,"post",post),self.assertLogs("uvicorn.error","WARNING") as log:
                r=self.c.get(self.url+"current")
            self.assertEqual(r.status_code,503)
            self.assertIn("stockage",r.json()["detail"])
            self.assertNotIn("adresse-privee",r.text+str(log.output))
        self.assertEqual(self.rows()["total"],2)

    def test_settings_errors(self):
        for change in ({"SHEETFORGE_STORAGE":"supabse"},{"SUPABASE_SECRET_KEY":""},{"SUPABASE_SECRET_KEY":"sb_publishable_test"},
                       {"SUPABASE_SECRET_KEY":SECRET,"SUPABASE_URL":"http://projet-test.supabase.co"}):
            with self.subTest(change),patch.dict(os.environ,change),self.assertRaises(cloud.StorageUnavailable):
                owners.user_apps("compte")


class RealSQL(test_apps.TestCase):
    """Only with storage_server.mjs: what the browser's public key can reach."""

    def test_closed_to_browsers(self):
        server=os.environ.get("SHEETFORGE_TEST_STORAGE")
        if not server:
            self.skipTest("SHEETFORGE_TEST_STORAGE absent")
        for key,code in (("sb_publishable_test",403),("sb_secret_test",200)):
            for name,args in (("user_apps",{"p_user":"x"}),("app_owner",{"p_key":"x"}),("read_app",{"p_key":"x","p_known":None}),
                              ("detach_app",{"p_key":"x"}),("rename_app",{"p_key":"x","p_title":"x"}),("forget_user",{"p_user":"x"}),
                              ("save_app",{"p_key":"x","p_old":1,"p_new":2,"p_data":""}),("calls",{"p_user":None,"p_day":"x"}),
                              ("attach_app",{"p_key":"x","p_user":"x","p_title":"x","p_limit":0,"p_version":1,"p_data":""}),
                              ("take_use",{"p_user":"x","p_kind":"x","p_slot":"x","p_limit":0}),
                              ("uses",{"p_user":"x","p_kind":"x","p_slot":"x"}),("give_back",{"p_user":"x","p_day":"x"}),
                              ("take_call",{"p_user":"x","p_day":"x","p_limit":0,"p_total":0}),
                              ("list_apps",{}),
                              ("restore_app",dict(p_key="x",p_user="x",p_email="x",p_title="x",p_created=0,p_version=1,p_data="",p_confirmed=False))):
                with self.subTest(key=key,name=name):
                    r=requests.post(f"{server}/rest/v1/rpc/sheetforge_{name}",headers={"apikey":key},json=args,timeout=30)
                    self.assertEqual(r.status_code,code,r.text)
