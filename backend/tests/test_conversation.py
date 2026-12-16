import json
from unittest import TestCase
from unittest.mock import patch, Mock

from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_questions import book


class ConversationTests(TestCase):
    def setUp(self):
        self.raw = book([["Paris", 10], ["Cergy", 30], ["Paris", 12], ["Lyon", 9]])

    def query(self, text, previous=None):
        data = {"message": text, "worksheet": "Ventes"}
        if previous is not None:
            data.update(context_id=previous["context_id"], previous_plan=json.dumps(previous["plan"]))
        with TestClient(app) as client:
            return client.post("/api/agent/query", files={"file": ("sample.xlsx", self.raw)}, data=data)

    def test_followups(self):
        prev = None
        for message, expected in [("Somme de Montant par Ville", 30), ("Et à Paris ?", 22),
                                  ("Et la moyenne ?", 11), ("Et à Lyon ?", 9),
                                  ("Sans filtre", 15.25), ("Combien de lignes ?", 4)]:
            answer = self.query(message, prev)
            self.assertEqual(answer.status_code, 200, answer.text)
            prev = answer.json()
            self.assertEqual(prev["rows"][0]["result"], expected)
            self.assertEqual(prev["usage"]["api_calls"], 0)

    def test_top(self):
        prev = self.query("Somme de Montant").json()
        groups = self.query("Et par Ville ?", prev).json()
        self.assertEqual(len(self.query("Top 2", groups).json()["rows"]), 2)

    def test_different_file(self):
        prev = self.query("Somme de Montant").json()
        self.raw = book([["Paris", 999]])
        self.assertEqual(self.query("Et à Paris ?", prev).status_code, 409)

    def test_bad_context(self):
        prev = self.query("Somme de Montant").json()
        prev["plan"]["operation"] = "delete"
        self.assertEqual(self.query("Et à Paris ?", prev).status_code, 422)

    @patch("backend.app.api.questions.requests.post")
    def test_context_for_model(self, post):
        prev = self.query("Somme de Montant").json()
        response = Mock()
        response.json.return_value = {"message":{"content":'{"operation":"avg","column":"Montant"}'}}
        post.return_value = response
        answer = self.query("Quel est le panier moyen ?", prev).json()
        self.assertEqual(answer["rows"][0]["result"],15.25)
        payload = json.loads(post.call_args.kwargs["json"]["messages"][1]["content"])
        self.assertEqual(payload["previous_plan"], prev["plan"])
        self.assertNotIn("Paris", str(payload))
