import json
from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_workbook_brain import make_book
from backend.tests.test_qwen_analysis import response


class RecordsV4(TestCase):
    def setUp(self):
        self.client=TestClient(app)
        self.raw=make_book({
            "Clients":[["ID_Client","Nom","Ville","Budget","Email"],["A-01","Bora","Paris",10,"secret@example.com"],
                       ["A-02","Bora","Paris",20,None],["A-03","Solo","Lyon",60,None]],
            "Ventes":[["Commande","ID_Client","Montant","Statut"],["V-10","A-01",50,"Impayé"],
                      ["V-11","A-01",100,"Payé"],["V-12","A-02",14,"Payé"]]})

    def ask(self,q,prev=None):
        d=dict(message=q,worksheet="Clients",mode="auto",interactive="true")
        if prev:
            d.update(context_id=prev['context_id'],focus=json.dumps(prev['focus']))
        return self.client.post("/api/agent/query",files={"file":("a.xlsx",self.raw)},data=d)

    def test_chain(self):
        a=self.ask("Fiche A-01").json()
        self.assertNotIn("secret@example.com",str(a))
        self.assertIn("2 lignes liées",str(a))
        b=self.ask("Ses difficultés",a).json()
        self.assertIn("V-10",str(b))
        self.assertNotIn("V-12",str(b))
        c=self.ask("Compare par ville",b).json()
        self.assertIn("contre 20",str(c))
        d=self.ask("Ses enregistrements",c).json()
        self.assertIn("V-11",str(d))
        self.assertNotIn("V-12",str(d))

    def test_ambiguous(self):
        a=self.ask("Qui est Bora ?").json()
        self.assertFalse(a['focus'])
        self.assertEqual(len(a["choices"]),2)
        b=self.ask(a["choices"][1]).json()
        self.assertEqual(b["focus"]["row"],3)

    def test_prefix(self):
        self.assertIn("Aucune fiche",str(self.ask("Fiche A-0").json()))

    def test_filter(self):
        a=self.ask("Liste les clients à Paris").json()
        self.assertEqual(len(a['choices']),2)
        self.assertNotIn("A-03",str(a))

    def test_change_workbook(self):
        a=self.ask("Fiche A-01").json()
        self.raw=make_book({"Clients":[["Nom"],["Autre"]]})
        self.assertEqual(self.ask("Ses difficultés",a).status_code,409)

    def test_missing_field(self):
        a=self.ask("Fiche A-01").json()
        b=self.ask("Quelle est sa profession ?",a).json()
        self.assertIn("Champs disponibles",str(b))
        self.assertNotIn("secret@example.com",str(b))

    def test_readonly(self):
        a=self.ask("Supprime A-01").json()
        self.assertEqual(a["worksheet"],"Lecture seule")
        self.assertFalse(a["applied"])

    @patch("backend.app.agents.qwen_analysis.requests.post")
    def test_natural_recovery(self,post):
        post.return_value=response({"operation":"count","source_sheet":"Clients"})
        a=self.ask("Dresse un portrait de notre activité").json()
        self.assertEqual(a["kind"],"clarify")
        self.assertNotIn("propositions",str(a))
        self.assertNotIn("Qwen",str(a))
        self.assertEqual(a["usage"]["api_calls"],2)
        self.assertGreater(len(a["choices"]),1)

    def test_no_mix(self):
        a=self.ask("Fiche A-01").json()
        b=self.ask("Et pour A-03 ?",a).json()
        self.assertIn("Solo",str(b))
        self.assertNotIn("Bora",str(b))

    def test_incomplete(self):
        a=self.ask("Fiche A-03").json()
        self.assertIn("0 lignes liées",str(a))

    def test_pagination(self):
        self.raw=make_book({"Clients":[["Nom","ID_Client"]]+[["Bora",i] for i in range(1,9)]})
        a=self.ask("Fiche Bora").json()
        self.assertEqual(len(a["choices"]),6)
        b=self.ask(a["choices"][-1]).json()
        self.assertEqual(len(b["choices"]),3)

    def test_priorities(self):
        a=self.ask("Que dois-je vérifier en priorité ?").json()
        self.assertIn("Impayé",str(a))
        self.assertEqual(self.ask(a["choices"][0]).json()["focus"],{"sheet":"Ventes","row":2})
