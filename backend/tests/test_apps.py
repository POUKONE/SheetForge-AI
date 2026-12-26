import os
import json
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from openpyxl import load_workbook
from fastapi.testclient import TestClient
from backend.tests.test_workbook_brain import make_book
from backend.tests.account_helper import isolate_accounts, sign_in
from backend.app.main import app


class Apps(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        env=patch.dict(os.environ,{"SHEETFORGE_APPS_DIR":tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.c=TestClient(app)
        self.addCleanup(self.c.close)
        isolate_accounts(self)
        sign_in(self.c)
        self.book=make_book({"Sites":[["Code_Site","Ville","Email"],["A01","Paris","confidentiel@local"],["B02","Nice","secret@local"]],
          "Mesures":[["Site_ID","Energie","Alerte"],["A01",15,'=IF(B2>20,"Haut","Bas")'],["B02",25,'=IF(B3>20,"Haut","Bas")']]})
        self.plan={"title":"Observatoire","approved":True,"modules":[
            dict(sheet="Sites",title="Sites",fields=["Code_Site","Ville"],editable=True),
            dict(sheet="Mesures",title="Suivi",fields=["Site_ID","Energie","Alerte"],editable=True,measure="Energie",agg="sum",group="Alerte")]}
        self.url="/api/apps/"

    def generate(self,expected=200,preview=False):
        r=self.c.post(self.url+"generate",data={} if preview else {"blueprint":json.dumps(self.plan)},files={"file":("a.xlsx",self.book)})
        self.assertEqual(r.status_code,expected,r.text[:300])
        if "key" in r.json():
            self.c.headers["X-App-Key"]=r.json()["key"]
        return r.json()

    def rows(self,index=1,**kwargs):
        r=self.c.get(self.url+"rows",params={"index":index,**kwargs})
        self.assertEqual(r.status_code,200)
        return r.json()

    def write(self,expected=200,**opts):
        body=dict(index=1,version=1,action="add",values=["A01","45","fake"],confirmed=True)
        body.update(opts)
        r=self.c.post(self.url+"records",json=body)
        self.assertEqual(r.status_code,expected,r.text)
        return r.json()

    def test_preview_approval(self):
        self.assertNotIn("Email",str(self.generate(preview=True)))
        self.plan["approved"]=False
        self.generate(409)
        self.assertFalse(list(self.root.iterdir()))

    def test_field_exclusion(self):
        self.plan["modules"][0]["fields"].append("Email")
        self.generate(422)

    def test_dashboard(self):
        self.generate()
        self.assertEqual(self.rows()["value"],40)
        self.assertEqual(self.rows(q="a01")["total"],1)
        self.assertEqual(self.rows(category="Haut")["value"],25)
        self.assertEqual(self.rows(0,q="confidentiel")["total"],0)

    def test_access(self):
        self.generate()
        self.c.headers["X-App-Key"]="a"*64
        self.assertEqual(self.c.get(self.url+"current").status_code,404)

    def test_confirm(self):
        self.generate()
        self.write(409,confirmed=False)
        self.assertEqual(self.rows()["total"],2)

    def test_edit_rule_and_chat(self):
        self.generate()
        row=self.rows()["rows"][0]
        self.write(action="edit",id=row["id"],values=["A01","30","Bas"])
        self.assertEqual(self.rows()["rows"][0]["values"][2],"Haut")
        r=self.c.get(self.url+"export")
        x=load_workbook(BytesIO(r.content))
        self.assertEqual(x["Mesures"]["B2"].value,30)
        self.assertEqual(x["Sites"].max_column,2)
        r=self.c.post("/api/agent/query",files={"file":("a.xlsx",r.content)},data={"message":"Somme de Energie","header_row":"1"})
        self.assertEqual(r.json()["rows"][0]["result"],55)

    def test_readonly(self):
        self.plan["modules"][1]["editable"]=False
        self.generate()
        self.write(403)

    def test_revision(self):
        self.generate()
        self.write(422)  # A01 already exists in this two-key input.
        self.write(values=["C03","45","fake"])
        self.write(409)
        self.assertEqual(self.rows()["value"],85)

    def test_delete(self):
        self.generate()
        i=self.rows()["rows"][0]["id"]
        self.write(action="delete",id=i)
        self.assertEqual(self.rows()["total"],1)

    def test_protect_links(self):
        self.book=make_book({"Sites":[["Code_Site","Ville"],["A01","Paris"],["B02","Nice"]],
           "Mesures":[["Site_ID","Energie","Alerte"],["A01",15,"Bas"],["A01",25,"Haut"]]})
        self.generate()
        i=self.rows(0)["rows"][0]["id"]
        self.write(422,action="delete",index=0,id=i)
        self.write(422,values=["X99","99","Bas"])

    def test_remove_app(self):
        self.generate()
        self.assertEqual(self.c.delete(self.url+"current").status_code,409)
        self.assertEqual(self.c.delete(self.url+"current?confirmed=true").status_code,200)
        self.assertEqual(self.c.get(self.url+"current").status_code,404)

    def test_frozen(self):
        self.plan["modules"][1]["fields"]=["Site_ID","Alerte"]
        self.plan["modules"][1]["agg"]="count"
        self.generate(422)

    def test_limit(self):
        self.book=make_book({"Sites":[["Code_Site","Ville"]]+[[f"A{i}","Nice"] for i in range(10000)]})
        self.plan["modules"]=self.plan["modules"][:1]
        self.generate()
        self.assertEqual(len(self.rows(0,page=399)["rows"]),25)
        self.write(422,index=0,values=["Z","Paris"])

    def test_demo_end_to_end(self):
        from demo_v6 import create_demo
        buf=BytesIO()
        create_demo(buf)
        self.book=buf.getvalue()
        self.plan["modules"][0]["fields"]=["Code_Site","Region","Responsable"]
        self.plan["modules"][1].update(sheet="Releves",fields=["Site_ID","Date","Energie","Temperature","Alerte"])
        self.assertNotIn("key",self.generate(preview=True))
        self.generate()
        first=self.rows()
        self.assertEqual(first["value"],110)
        self.assertEqual(self.rows(category="Au-dessus")["total"],1)
        self.write(id=first["rows"][2]["id"],action="edit",values=["A01","2026-02","35","15","ignore"])
        self.assertEqual(self.rows(category="Au-dessus")["total"],2)
        self.assertEqual(self.rows()["value"],125)
        r=self.c.get(self.url+"export")
        result=self.c.post("/api/agent/query",files={"file":("a.xlsx",r.content)},data={"message":"Somme de Energie","header_row":"1"})
        self.assertEqual(result.json()["rows"][0]["result"],125)
        with TestClient(app) as new:
            new.headers["X-App-Key"]=self.c.headers["X-App-Key"]
            new.headers["Authorization"]=self.c.headers["Authorization"]
            self.assertEqual(new.get(self.url+"rows?index=1").json()["value"],125)

    def configure(self,expected=200,**changes):
        body=dict(version=1,title="Mon suivi",about="Pour l’équipe",modules=["Lieux","Mesures"],tabs=["records"])
        body.update(changes)
        r=self.c.post(self.url+"settings",json=body)
        self.assertEqual(r.status_code,expected,r.text)
        return r.json()

    def test_tabs(self):
        self.generate()
        self.assertEqual(self.c.get(self.url+"current").json()["tabs"],["analytics","records","assistant"])
        self.plan["tabs"]=["assistant","analytics"]
        self.generate()
        self.assertEqual(self.c.get(self.url+"current").json()["tabs"],["analytics","assistant"])
        self.plan["tabs"]=["secret"]
        self.generate(422)

    def test_apps_created_before_tabs(self):
        self.generate()
        from backend.app.api.apps import session
        with session(self.c.headers["X-App-Key"],True) as (db,spec,_):
            del spec["tabs"]
            db.execute("UPDATE app SET config=?",(json.dumps(spec),))
        self.assertEqual(len(self.c.get(self.url+"current").json()["tabs"]),3)

    def test_settings(self):
        self.generate()
        before=self.rows()
        self.configure()
        after=self.c.get(self.url+"current").json()
        self.assertEqual((after["title"],after["about"],after["tabs"],after["version"]),("Mon suivi","Pour l’équipe",["records"],2))
        self.assertEqual([m["title"] for m in after["modules"]],["Lieux","Mesures"])
        self.assertEqual(self.c.get(self.url+"mine").json()[0]["title"],"Mon suivi")
        self.assertEqual((self.rows()["rows"],self.rows()["value"]),(before["rows"],before["value"]))

    def test_settings_refused(self):
        self.generate()
        self.configure(409,version=9)
        self.configure(422,version=1,modules=["Lieux"])
        self.configure(422,modules=["Lieux"," "])
        self.configure(422,title="  ")
        self.configure(422,tabs=["autre"])
        self.assertEqual(self.c.get(self.url+"current").json()["title"],"Observatoire")
        sign_in(self.c,"autre@exemple.fr")
        self.configure(404)

    def test_linked(self):
        from demo_v6 import create_demo
        buf=BytesIO()
        create_demo(buf)
        self.book=buf.getvalue()
        self.plan["modules"][0]["fields"]=["Code_Site","Region"]
        self.plan["modules"][1].update(sheet="Releves",fields=["Site_ID","Date","Energie","Alerte"])
        self.generate()
        get=lambda index,id:self.c.get(self.url+"linked",params=dict(index=index,id=id))
        site=self.rows(0)["rows"][0]
        children=[r for r in self.rows()["rows"] if r["values"][0]==site["values"][0]]
        found=get(0,site["id"]).json()
        self.assertEqual([(x["index"],x["parent"],x["total"]) for x in found],[(1,False,len(children))])
        self.assertEqual(found[0]["rows"],children)
        back=get(1,children[0]["id"]).json()
        self.assertEqual([(x["index"],x["parent"],x["rows"]) for x in back],[(0,True,[site])])
        # A record of another module is not reachable through the wrong index.
        self.assertEqual(get(0,children[0]["id"]).status_code,404)
        sign_in(self.c,"autre@exemple.fr")
        self.assertEqual(get(0,site["id"]).status_code,404)
