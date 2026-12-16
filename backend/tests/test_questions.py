from io import BytesIO
from unittest import TestCase
from unittest.mock import patch, Mock

from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend.app.main import app


def book(rows):
    f = Workbook(write_only=True)
    s = f.create_sheet("Ventes")
    s.append(["Ville", "Montant"])
    for row in rows:
        s.append(row)
    data = BytesIO()
    f.save(data)
    return data.getvalue()


class Questions(TestCase):
    def setUp(self):
        self.data = book([["Paris", 10], ["Cergy", 30], ["Paris", 12.5], ["Lyon", None]])

    def query(self, text, worksheet="Ventes"):
        with TestClient(app) as c:
            return c.post("/api/agent/query", files={"file": ("ventes.xlsx", self.data)},
                          data={"message": text, "worksheet": worksheet})

    def test_local(self):
        for question, value in [("Moyenne de Montant", 17.5), ("Somme de Montant", 52.5),
                                ("Maximum de Montant", 30), ("Minimum de Montant", 10),
                                ("Valeurs distinctes de Ville", 3), ("Combien de lignes ?", 4),
                                ("Valeurs manquantes de Montant", 1)]:
            with self.subTest(question=question):
                data = self.query(question).json()
                self.assertEqual(data["rows"][0]["result"], value)
                self.assertFalse(data["applied"])
                self.assertEqual(data["usage"]["api_calls"], 0)

    def test_group_local(self):
        data = self.query("Somme de Montant par Ville").json()
        self.assertEqual(data["usage"]["api_calls"], 0)
        self.assertEqual([x["group"] for x in data["rows"]], ["Cergy", "Paris", "Lyon"])

    def test_large(self):
        self.data = book([["Site", x % 1000] for x in range(10000)])
        self.assertEqual(self.query("Quelle est la moyenne de Montant ?").json()["rows"][0]["result"], 499.5)

    def test_invalid(self):
        self.assertEqual(self.query("Somme de Ville").status_code, 422)
        self.assertEqual(self.query("Combien de lignes ?", "Absente").status_code, 422)

    def test_formula(self):
        self.data = book([["Paris", "=2+3"]])
        self.assertEqual(self.query("Moyenne de Montant").status_code, 422)

    def planned(self, plan, question="Calcule un classement"):
        response = Mock()
        response.json.return_value = {"message": {"content": plan}}
        with patch("backend.app.api.questions.requests.post", return_value=response) as post:
            result = self.query(question)
            self.assertNotIn("Cergy", str(post.call_args.kwargs["json"]["messages"]))
            return result

    def test_ranking(self):
        data = self.planned('{"operation":"sum","column":"Montant","group_by":"Ville","limit":2}').json()
        self.assertEqual([x["result"] for x in data["rows"]], [30, 22.5])
        self.assertEqual(data["groups"], 3)

    def test_filter(self):
        data = self.planned('{"operation":"count","filter_column":"Montant","comparison":">","value":10}',"Combien de lignes au-dessus de 10 ?").json()
        self.assertEqual(data["matched"], 2)

    def test_text_filter(self):
        data = self.planned('{"operation":"sum","column":"Montant","filter_column":"Ville","comparison":"=","value":"Paris"}',"Somme à Paris").json()
        self.assertEqual(data["rows"][0]["result"], 22.5)

    def test_reject(self):
        for plan in ['{"operation":"sum","column":"Absent"}','{"operation":"clarify"}',
                     '{"operation":"count","limit":200}', '{"operation":"count","sql":"SELECT 1"}',
                     '{"operation":"count","filter_column":"Ville"}']:
            self.assertEqual(self.planned(plan).status_code, 422)
