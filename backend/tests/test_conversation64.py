from unittest import TestCase
from unittest.mock import patch
from io import BytesIO
import json
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_workbook_brain import make_book
from backend.app.services.conversation64 import Reading
from demo_v6 import create_demo


class Conversation64(TestCase):
    def setUp(self):
        buf=BytesIO()
        create_demo(buf)
        self.book=buf.getvalue()
        self.c=TestClient(app)
        self.addCleanup(self.c.close)
        self.prev=None

    def query(self,text,result=None,mode="local",status=200):
        data=dict(message=text,interactive=True,conversation=True,discovery_mode=mode,mode="auto",header_row=1)
        if self.prev:
            data.update(context_id=self.prev["context_id"],previous_plan=json.dumps(self.prev["plan"]))
        r=self.c.post("/api/agent/query",data=data,files={"file":("test.xlsx",self.book)})
        self.assertEqual(status,r.status_code,r.text[:300])
        a=r.json()
        if result is not None:
            self.assertEqual(a.get("rows",[{}])[0].get("result"),result,str(a)[:520])
        if "plan" in a:
            self.prev=a
        return a

    def test_chain(self):
        a=self.query("Quelle est la somme de l’énergie pour le Nord en janvier 2026 ?",50)
        self.assertIn("Code_Site",str(a["sources"]))
        self.query("Et pour le Sud ?",30)
        b=self.query("Compare avec février",10)
        self.assertIn("-66",str(b["commentary"]))
        self.query("Tous les mois",40)
        self.query("Et la moyenne ?",20)
        self.query("Sans filtre",27.5)
        self.query("Et par région ?",35)

    def test_education(self):
        self.book=make_book({"Dossiers":[["Filiere","Note","Date"],["Data",13,"2026-01-05"],["Data",7,"2026-01-30"],["Droit",16,"2026-01-02"]]})
        self.query("Moyenne de Note pour Data en janvier",10)
        self.query("Et pour Droit ?",16)
        self.query("Compare avec Data",10)
        self.assertEqual(self.query("Et en mars ?")["kind"],"clarify")
        self.query("Et pour Droit ?",16)

    def test_year(self):
        self.book=make_book({"Journal":[["Quantite","Date"],[3,"2025-01"],[8,"2026-01"]]})
        self.assertEqual(self.query("Somme de Quantite en janvier")["kind"],"clarify")
        self.query("Somme de Quantite en janvier 2026",8)
        self.query("Et en janvier 2025 ?",3)

    def test_category(self):
        self.book=make_book({"Suivi":[["Origine","Destination","Distance","Date"],["Paris","Lyon",10,"2026-01"],["Lyon","Paris",22,"2026-01"]]})
        self.query("Somme de Distance en janvier",32)
        self.assertEqual(self.query("Et pour Paris ?")["kind"],"clarify")
        self.query("Et pour origine Paris ?",10)

    def test_scope(self):
        self.query("Somme de Energie en janvier",80)
        self.book=make_book({"Autre":[["Date","Energie"],["2026-01",19]]})
        self.query("Et en février ?",status=409)

    def test_model(self):
        self.query("Somme de Energie en janvier",80)
        with patch("backend.app.services.conversation64.Local.request") as model:
            for reply,expected in [(Reading(lead=1,question=0),"Qwen"),(None,"locale"),(Reading(lead=-1,question=12),"locale")]:
                model.return_value=reply
                a=self.query("Explique ce résultat",80,"hybrid")
                self.assertIn(expected,a["reading_origin"])

    def test_confirm_rewrite(self):
        from backend.app.services.conversation64 import Suggestion
        self.query("Somme de Energie pour le Nord en janvier",50)
        with patch("backend.app.services.conversation64.Local.request",return_value=Suggestion(choice=0)):
            r=self.query("Et si on regardait plutôt le Sud ?",mode="hybrid")
        self.assertEqual(r["kind"],"clarify")
        self.assertNotIn("rows",r)
        self.assertIn("Sud",r["choices"][0])
        self.query(r["choices"][0],30)

    def test_same_context_10k(self):
        self.book=make_book({"Activite":[["Service","Delai","Date"]]+[["Jour" if i%2 else "Nuit",i,"2026-02"] for i in range(10000)]})
        self.query("Moyenne de Delai pour Nuit en février 2026",4999)
        self.query("Et pour Jour ?",5000)
        self.query("Compare avec Nuit",4999)

    def test_switch(self):
        self.query("Somme de Energie en janvier",80)
        self.query("Et la moyenne de Temperature ?",19.5)
        self.query("Et en février ?",17)
        self.query("Et par région ?",19)
