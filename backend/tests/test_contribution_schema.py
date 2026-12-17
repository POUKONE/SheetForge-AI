from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_discovery import DATA, make_book, reply


class ContributionTests(TestCase):
    def ask(self,question,replies):
        with TestClient(app) as api, patch("backend.app.agents.context_model.requests.post",side_effect=replies) as post:
            r=api.post("/api/agent/query",files={"file":("a.xlsx",make_book(DATA))},
                       data={"message":question,"discovery_mode":"hybrid"})
            self.assertEqual(r.status_code,200)
            return r.json(),post.call_args_list

    def test_additive_schema(self):
        def answer(url,**kwargs):
            payload=kwargs["json"]
            props=payload["format"]["properties"]
            if "aggregate" in props:
                self.assertIn("aggregate",payload["format"]["required"])
                self.assertEqual(props["aggregate"]["enum"],["sum"])
                return reply(dict(operation="contributions",sheet="Releves",measure="Energie",time="Date",
                                  group="Region",aggregate="sum"))
            return reply(dict(lead=0,evidence=[1],check="Les périodes sont-elles complètes ?"))
        a,calls=self.ask("Pourquoi cette baisse d'énergie par région ?",answer)
        self.assertEqual(len(calls),2)
        self.assertEqual(a["study"]["origin"],"Qwen + validation Python")
        self.assertIn("Nord · -30 (60 %",str(a["overview"]))

    def test_mean_request_not_overridden(self):
        a,calls=self.ask("Pourquoi cette baisse d’énergie moyenne par région ?",[])
        self.assertEqual(len(calls),0)
        self.assertEqual(a["kind"],"clarify")

    def test_mean_comparison(self):
        a,calls=self.ask("Compare l’énergie moyenne par région",[
            reply(dict(operation="compare",sheet="Releves",measure="Energie",group="Region",aggregate="mean")),
            reply(dict(lead=0,evidence=[1],check="Les groupes sont-ils comparables ?"))])
        self.assertIn("mean",calls[0].kwargs["json"]["format"]["properties"]["aggregate"]["enum"])
        self.assertEqual(a["study"]["plan"]["aggregate"],"mean")
        self.assertIn("Nord · 35",str(a["overview"]))

    def test_noncompliant_model_stays_visible(self):
        bad=dict(operation="contributions",sheet="Releves",measure="Energie",time="Date",group="Region",aggregate="mean")
        a,calls=self.ask("Pourquoi cette baisse d'énergie par région ?",[
            reply(bad),reply(bad),reply(dict(lead=0,evidence=[1],check="Les périodes sont-elles complètes ?"))])
        self.assertEqual(a["study"]["origin"],"Python")
        self.assertEqual(a["diagnostic"]["attempts"][1]["differences"],["aggregate"])
