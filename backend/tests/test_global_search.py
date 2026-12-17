import json
from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_workbook_brain import make_book

DATA = {
    "Accueil": [["Titre"], ["Sommaire"]],
    "Clients": [["ID_Client","Prenom","Nom","Ville","Budget"],
                ["C1","Éva","Ndi","Paris",120],["C2","Léo","Baba","Lyon",60],
                ["C3","Léo","Baba","Paris",90]],
    "Ventes": [["ID_Vente","ID_Client","Montant","Statut"],
               ["V1","C1",40,"Payé"],["V2","C1",60,"Impayé"],
               ["V3","C2",50,"Payé"],["V4","C3",10,"Payé"]]
}


class GlobalTests(TestCase):
    def setUp(self):
        self.client=TestClient(app)
        self.addCleanup(self.client.close)
        self.book=make_book(DATA)
        mocked=patch("backend.app.agents.qwen_analysis.requests.post",side_effect=AssertionError("unexpected call"))
        mocked.start()
        self.addCleanup(mocked.stop)

    def ask(self,q,prior=None,code=200,**fields):
        if prior:
            fields.update(context_id=prior["context_id"],focus=json.dumps(prior["focus"]))
        r=self.client.post("/api/agent/query",files={"file":("test.xlsx",self.book)},data={"message":q,**fields})
        self.assertEqual(r.status_code,code,r.text)
        return r.json()

    def test_name(self):
        self.assertEqual(self.ask("Quel est le budget d'Eva Ndi ?")["focus"],dict(sheet="Clients",row=2))

    def test_link(self):
        r=self.ask("Somme des montants des ventes de C1")
        self.assertIn("100",str(r["overview"]))
        self.assertIn("Ventes",str(r["overview"]))
        self.assertIn("120",str(self.ask("Et son budget ?",r)["overview"]))

    def test_filter(self):
        r=self.ask("Combien de ventes en impayé pour C1 ?")
        self.assertIn("1 enregistrement",str(r["overview"]))

    def test_homonyms(self):
        r=self.ask("Leo Baba")
        self.assertIn("2 correspondances",str(r))
        self.assertEqual(self.ask(r["choices"][0])["focus"]["row"],3)
        self.assertEqual(self.ask("Leo Baba de Paris")["focus"]["row"],4)

    def test_source_choice(self):
        self.book=make_book({"Nord":[["Montant"],[21]],"Sud":[["Montant"],[81],[7]]})
        r=self.ask("Somme des montants")
        self.assertEqual(r["kind"],"clarify")
        self.assertEqual([self.ask(q)["rows"][0]["result"] for q in r["choices"]],[21,88])

    def test_total(self):
        self.assertEqual(self.ask("Somme des montants")["rows"][0]["result"],160)

    def test_new_workbook(self):
        r=self.ask("C1")
        self.book=make_book({"Nouvelle":[["Nom"],["Alice"]]})
        self.ask("Son budget ?",r,409)

    def test_new_person(self):
        self.assertEqual(self.ask("C2",self.ask("C1"))["focus"]["row"],3)

    def test_missing_sheet(self):
        self.ask("C1",worksheet="Inconnue",code=422)

    def test_empty_selection(self):
        self.assertIn("Clients · 3 lignes",str(self.ask("Combien de lignes ?",worksheet="")))

    def test_write_guard(self):
        self.assertIn("Aucune donnée modifiée",str(self.ask("Supprime C1")))

    def test_pronoun_without_any_name(self):
        self.assertEqual(self.ask("Quel est son budget ?")["kind"],"clarify")

    def test_unknown_reference(self):
        self.assertNotIn("120",str(self.ask("Et son budget pour CLI-999 ?",self.ask("C1"))["overview"]))

    def test_page(self):
        self.book=make_book({"Dossiers":[["ID","Nom","Ville"]]+[[f"Z{i}","Diane",f"Lieu{i}"] for i in range(7)]})
        first=self.ask("Diane")
        self.assertIn("Lieu0",str(first))
        self.assertIn("Lieu6",str(self.ask(first["choices"][-1])))
