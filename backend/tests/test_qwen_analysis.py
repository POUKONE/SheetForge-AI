import json
from unittest import TestCase
from unittest.mock import Mock,patch
import requests
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_workbook_brain import make_book,TABLES


def response(*steps):
    r=Mock(status_code=200)
    r.json.return_value={"message":{"content":json.dumps({"steps":steps})},"prompt_eval_count":200,"eval_count":50}
    return r


SUM=dict(source_sheet="Ventes",operation="sum",column="CA",group_by="Ville")
AVG={**SUM,"operation":"avg"}


@patch("backend.app.agents.qwen_analysis.requests.post")
class QwenTests(TestCase):
    def setUp(self):
        self.raw=make_book({"Accueil":TABLES["Accueil"],"Ventes":TABLES["Ventes"]})
        self.client=TestClient(app)

    def ask(self,q,mode="qwen"):
        return self.client.post("/api/agent/query",files={"file":("a.xlsx",self.raw)},
                                data={"worksheet":"Accueil","message":q,"mode":mode})

    def test_multi(self,post):
        post.return_value=response(SUM,AVG)
        a=self.ask("Ventile par ville le CA total puis le CA moyen","auto").json()
        self.assertEqual(a["rows"][0]["result"],130)
        self.assertEqual(a["additional"][0]["rows"][0]["result"],90)
        self.assertEqual(a["usage"]["api_calls"],1)
        self.assertNotIn("Paris",post.call_args.kwargs["json"]["messages"][1]["content"])

    def test_repair(self,post):
        post.side_effect=[response({**SUM,"column":"Inventé"}),response(SUM)]
        a=self.ask("Somme de CA par ville").json()
        self.assertEqual(a["usage"]["total_tokens"],500)
        self.assertEqual(a["usage"]["api_calls"],2)
        self.assertIn("validation_error",post.call_args.kwargs["json"]["messages"][-1]["content"])

    def test_discard(self,post):
        post.return_value=response({**SUM,"sql":"DELETE"})
        self.assertEqual(self.ask("Somme de CA").status_code,422)
        self.assertEqual(post.call_count,2)

    def test_threshold(self,post):
        post.return_value=response(SUM)
        self.assertEqual(self.ask("Somme du CA supérieur à 20 par ville").status_code,422)

    def test_city(self,post):
        post.return_value=response(SUM)
        self.assertEqual(self.ask("Somme du CA à Paris").status_code,422)

    def test_offline(self,post):
        post.side_effect=requests.ConnectionError
        self.assertEqual(self.ask("Somme de CA par ville").status_code,503)
        self.assertEqual(self.ask("Somme de CA par ville","auto").json()["usage"]["api_calls"],0)
        self.assertEqual(post.call_count,1)

    def test_no_write(self,post):
        self.assertFalse(self.ask("Supprime les ventes").json()["applied"])
        post.assert_not_called()

    def test_no_remote(self,post):
        with patch("backend.app.agents.qwen_analysis.OLLAMA_BASE_URL","https://example.com"):
            self.assertEqual(self.ask("Somme de CA").status_code,503)
            post.assert_not_called()
