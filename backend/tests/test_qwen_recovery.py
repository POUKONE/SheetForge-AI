from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_discovery import DATA, make_book, reply


class RecoveryTests(TestCase):
    def run_attempts(self,second):
        wrong=dict(operation="trend",sheet="Releves",measure="Energie",time="Date")
        answers=[reply(wrong),reply(second or wrong),reply(dict(lead=2,evidence=[0,1],check="Les périodes sont-elles complètes ?"))]
        with TestClient(app) as client, patch("backend.app.agents.context_model.requests.post",side_effect=answers) as model:
            response=client.post("/api/agent/query",files={"file":("a.xlsx",make_book(DATA))},
                data=dict(message="Pourquoi cette baisse d'énergie par région ?",discovery_mode="hybrid"))
            self.assertEqual(response.status_code,200)
            result=response.json()
            self.assertEqual(result["usage"]["api_calls"],3)
            self.assertEqual(result["usage"]["total_tokens"],84)
            self.assertIn("Nord · -30 (60 %",str(result["overview"]))
            self.assertTrue(result["study"]["interpreted"])
            self.assertEqual(result["diagnostic"]["attempts"][0]["differences"],["operation","group"])
            fields=model.call_args_list[0].kwargs["json"]["format"]["properties"]
            self.assertEqual(fields["sheet"]["enum"],["Releves"])
            self.assertIn("Region",fields["group"]["enum"])
            return result

    def test_persistent_mismatch(self):
        r=self.run_attempts(None)
        self.assertEqual(r["study"]["origin"],"Python")
        self.assertEqual(r["study"]["model_plan"]["operation"],"trend")
        self.assertEqual(r["study"]["plan"]["operation"],"contributions")

    def test_repair(self):
        r=self.run_attempts(dict(operation="contributions",sheet="Releves",measure="Energie",group="Region",time="Date"))
        self.assertEqual(r["study"]["origin"],"Qwen + validation Python")
        self.assertEqual(r["diagnostic"]["attempts"][1]["differences"],[])
