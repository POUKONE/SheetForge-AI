"""Simple counting questions are computed without any model."""
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.tests.test_workbook_brain import make_book

SHOPS = [["Code_Magasin", "Magasin", "Region"], ["M1", "Lyon", "Sud-Est"], ["M2", "Lille", "Nord"],
         ["M3", "Metz", "Est"], ["M4", "Nancy", "Est"]]
CLIENTS = [["ID_Client", "Nom_Client", "Type_Client"], ["C1", "Ana", "Particulier"], ["C2", "Bob", "Particulier"],
           ["C3", "Cie", "Professionnel"]]
ORDERS = [["Num_Commande", "Code_Magasin", "Montant"], ["V1", "M1", 10], ["V2", "M1", 20], ["V3", "M2", 30],
          ["V4", "M3", 40], ["V5", "M4", 50]]
# No key here: Lyon is written on two rows.
VISITS = [["Magasin", "Note"], ["Lyon", 3], ["Lyon", 4], ["Lille", 5]]


class CountingTests(TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        mocked = patch("backend.app.agents.qwen_analysis.requests.post", side_effect=AssertionError("unexpected call"))
        mocked.start()
        self.addCleanup(mocked.stop)

    def rows(self, question, **sheets):
        book = make_book(sheets or {"Magasins": SHOPS, "Clients": CLIENTS, "Commandes": ORDERS})
        r = self.client.post("/api/agent/query", files={"file": ("test.xlsx", book)}, data=dict(
            message=question, interactive="true", conversation="true", discovery_mode="hybrid", mode="auto"))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["usage"]["api_calls"], 0)
        return {x["group"]: x["result"] for x in r.json()["rows"]}

    def test_sheet_and_column_with_the_same_name(self):
        for question in ("Combien de magasins ?", "Combien de magasins avons-nous ?", "Combien j’ai de magasins ?",
                         "Combien y a-t-il de magasins ?", "Il y a combien de magasins au total ?"):
            with self.subTest(question):
                self.assertEqual(self.rows(question), {None: 4})

    def test_the_verb_est_is_not_the_region(self):
        self.assertEqual(self.rows("Quel est le nombre total de magasins ?"), {None: 4})
        self.assertEqual(self.rows("Quelle est la somme de Montant ?"), {None: 150})
        self.assertEqual(self.rows("Combien de magasins dans l’Est ?"), {None: 2})

    def test_groups(self):
        self.assertEqual(self.rows("Combien de magasins par région ?"), {"Sud-Est": 1, "Nord": 1, "Est": 2})
        self.assertEqual(self.rows("Combien de clients par type ?"), {"Particulier": 2, "Professionnel": 1})

    def test_repeated_names_are_counted_once(self):
        self.assertEqual(self.rows("Combien de magasins ?", Magasins=VISITS), {None: 2})
