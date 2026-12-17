from base64 import b64decode
from io import BytesIO
from unittest import TestCase
from openpyxl import load_workbook
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_workbook_brain import make_book


class PrepTests(TestCase):
    def setUp(self):
        self.api=TestClient(app)
        self.addCleanup(self.api.close)
        self.raw=make_book({"Sites":[["ID_Site","Ville","Date","Total"],["a"," douala ","12/03/2026","=1+1"],
                                    ["b","DOUALA","13/03/2026",4],["c","Douala","14/03/2026",3]],
                            "Autre":[["Ville"],["Nice"]]})

    def post(self,path="workbooks/prepare",raw=None,expected=200,**opts):
        if path.endswith("prepare"):
            opts.setdefault("sheet","Sites")
        r=self.api.post("/api/"+path,files={"file":("a.xlsx",raw or self.raw)},data=opts)
        self.assertEqual(r.status_code,expected,r.text[:200])
        return r.json()

    def test_formula(self):
        self.assertEqual(self.post()["rows"][0]["cells"][-1],"=1+1")
        self.post(op="cell",col=4,row=2,value="4",expected=422)

    def test_key_and_header(self):
        self.post(op="cell",col=1,row=2,value="x",expected=422)
        self.post(op="cell",col=2,row=1,value="x",expected=422)

    def test_injection(self):
        self.post(op="cell",col=2,row=2,value="=1+1",expected=422)

    def test_preview(self):
        r=self.post(op="title",col=2)
        self.assertEqual(r["count"],2)
        copy=b64decode(r["candidate"])
        self.assertEqual(self.post()["rows"][0]["cells"][1]," douala ")
        self.assertEqual(self.post(raw=copy)["rows"][0]["cells"][1],"Douala")
        self.assertEqual(self.post(raw=copy,sheet="Autre")["rows"][0]["cells"][0],"Nice")
        self.assertEqual(self.post(raw=copy)["rows"][0]["cells"][3],"=1+1")
        self.post("workbooks/analyze",raw=copy)

    def test_date(self):
        r=self.post(op="date",col=3)
        self.assertTrue(load_workbook(BytesIO(b64decode(r["candidate"])))["Sites"]["C2"].is_date)
        self.post(op="date",col=2,expected=422)

    def test_page(self):
        raw=make_book({"Sites":[["Ville"]]+[["test"]]*10000})
        self.assertEqual(self.post(raw=raw,page=199)["rows"][-1]["line"],10001)

    def test_chat_after_change(self):
        copy=b64decode(self.post(op="cell",col=4,row=3,value="48")["candidate"])
        self.post("agent/query",raw=copy,message="Quelle est la somme du Total dans la feuille Sites ?",expected=422)

    def test_numeric_chat(self):
        raw=make_book({"Sites":[["Ville","Montant"],["Douala",4],["Nice",3]]})
        copy=b64decode(self.post(raw=raw,op="cell",col=2,row=2,value="48")["candidate"])
        r=self.post("agent/query",raw=copy,message="Somme des montants")
        self.assertEqual(r["rows"][0]["result"],51)

    def test_sales(self):
        raw=make_book({"Ventes":[["Commande","Client","Ville","Date","Montant","Quantité"],
                ["A","Lisa","Lyon","2026-01",60,2],["A","Lisa","Lyon","2026-01",40,3],
                ["B","Tom","Lyon","2026-01",60,1],["C","Lisa","Lyon","2026-02",40,1],
                ["D","Tom","Lyon","2026-02",20,6],["E","Max","Nice","2026-02",800,2]]})
        def ask(q):
            return self.post("agent/query",raw=raw,message=q)
        self.assertIn("5 commandes distinctes",str(ask("Que représente une ligne ?")))
        r=ask("Pourquoi le CA baisse à Lyon ?")
        self.assertEqual(r["kind"],"clarify")
        self.assertIn("60 %",str(ask(r["choices"][0])))
        opts=ask("Quels clients ont acheté moins à Lyon ?")["choices"]
        self.assertEqual(len(opts),3)
        self.assertIn("0 baisses",str(ask(opts[1])))
        self.assertIn("Lisa",str(ask(opts[2])))
