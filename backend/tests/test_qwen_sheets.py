from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_workbook_brain import make_book,TABLES
from backend.tests.test_qwen_analysis import response
from backend.app.agents.qwen_analysis import schema_for,resolve
from backend.app.services.query_engine import Plan

@patch("backend.app.agents.qwen_analysis.requests.post")
class SheetTests(TestCase):
    def setUp(self):
        self.raw=make_book({"Ventes":TABLES["Ventes"]})
        self.client=TestClient(app)
        self.step=dict(operation="sum",column="CA",group_by="Ville")

    def ask(self):
        return self.client.post("/api/agent/query",files={"file":("a.xlsx",self.raw)},
            data={"worksheet":"Ventes","message":"Somme de CA par Ville","mode":"qwen"})

    def test_missing(self,post):
        post.return_value=response(self.step)
        a=self.ask().json()
        self.assertEqual(a["worksheet"],"Ventes")
        self.assertEqual(a["rows"][0]["result"],130)
        self.assertEqual(post.call_count,1)
        spec=post.call_args.kwargs["json"]["format"]["properties"]["steps"]["items"]
        self.assertIn("source_sheet",spec["required"])
        self.assertEqual(spec["properties"]["source_sheet"]["enum"],["Ventes"])

    def test_spaces(self,post):
        post.return_value=response(dict(self.step,source_sheet=" ventes "))
        self.assertEqual(self.ask().json()["worksheet"],"Ventes")

    def test_unknown(self,post):
        post.return_value=response(dict(self.step,source_sheet="Achats"))
        r=self.ask()
        self.assertEqual(r.status_code,422)
        self.assertEqual(r.headers["X-SheetForge-Calls"],"2")
        self.assertEqual(r.headers["X-SheetForge-Tokens"],"500")
        self.assertIn("inconnu",r.json()["detail"])

    def test_multiple(self,post):
        self.raw=make_book({"Ventes":TABLES["Ventes"],"Achats":TABLES["Ventes"]})
        post.return_value=response(self.step)
        r=self.ask()
        self.assertEqual(r.status_code,422)
        self.assertIn("manquant",r.json()["detail"])
        self.assertEqual(post.call_args.kwargs["json"]["messages"][-2]["role"],"assistant")

    def test_normalization_collision(self,post):
        with self.assertRaises(ValueError):
            resolve([" Clients","Clients "],Plan(source_sheet="clients",operation="count"))

    def test_schema_isolation(self,post):
        schema_for(["Achats"])
        self.assertIn("Ventes",schema_for(["Ventes"])["properties"]["steps"]["items"]["properties"]["source_sheet"]["enum"])
        self.assertNotIn("source_sheet",Plan.model_json_schema()["required"])
