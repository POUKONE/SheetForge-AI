from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_discovery import DATA,make_book,reply


class ContextTests(TestCase):
    def setUp(self):
        self.api=TestClient(app)
        self.addCleanup(self.api.close)

    def call(self,tables=DATA,message=None,ai=False):
        fields={"discovery_mode":"local","message":message} if message else {"use_ai":ai}
        path="query" if message else "discover"
        r=self.api.post("/api/agent/"+path,files={"file":("test.xlsx",make_book(tables))},data=fields)
        self.assertEqual(r.status_code,200)
        return r.json()

    def test_sites(self):
        a=self.call()
        self.assertEqual(a["context"]["focus"],"Releves")
        self.assertIn("Energie",a["context"]["title"])
        self.assertEqual(a["tables"]["Sites"]["unit"]["keys"],["Code_Site"])
        g=a["tables"]["Releves"]["unit"]
        self.assertEqual(g["fields"],["Site_ID","Date"])
        self.assertEqual(g["precision"],"mois")
        self.assertEqual(g["distinct"],4)
        self.assertTrue(g["unique"])
        self.assertIn("par site et par mois",g["description"])

    def test_duplicate(self):
        extra=DATA["Releves"][1].copy()
        extra[2]=9
        g=self.call({**DATA,"Releves":DATA["Releves"]+[extra]})["tables"]["Releves"]["unit"]
        self.assertFalse(g["unique"])
        self.assertEqual(g["examples"],[[2,6]])
        self.assertEqual(g["repeated"],1)

    def test_missing_date(self):
        table=[r.copy() for r in DATA["Releves"]]
        table[1][1]=None
        g=self.call({**DATA,"Releves":table})["tables"]["Releves"]["unit"]
        self.assertFalse(g["unique"])
        self.assertEqual(g["incomplete"],1)

    def test_dates_normalized(self):
        g=self.call({"Suivi":[["ID_Lot","Date","Poids"],["B","2026-03-01",50],["B","01/03/2026",70]]})["tables"]["Suivi"]["unit"]
        self.assertFalse(g["unique"])
        self.assertEqual(g["distinct"],1)

    def test_unrelated(self):
        a=self.call({**DATA,"Paie":[["ID_Employe","Salaire"],["X",1500]]})
        self.assertTrue(a["context"]["mixed"])
        self.assertIsNone(a["context"]["focus"])

    def test_chat_target(self):
        a=self.call(message="Site_ID suffit-il à identifier une ligne ?")
        self.assertIn("2 valeurs distinctes sur 4",str(a))
        self.assertNotIn("Une fiche par valeur",str(a))
        b=self.call(message="Que représente une ligne dans la feuille Sites ?")
        self.assertIn("Code_Site",str(b))
        self.assertNotIn("Site_ID",str(b))

    def test_repair_model_fields(self):
        result={"purpose":"Suivi énergétique des sites","sheets":[dict(sheet=n,domain="Géographie",entity=n,
            grain="Site_ID",identifiers=["Site_ID","Region","Code_Site"],dimensions=[],indicators=[],
            relations=[],rules=[]) for n in DATA]}
        with patch("backend.app.agents.context_model.requests.post",return_value=reply(result)) as post:
            # Distinct workbook bytes to isolate the model response from cached profiles.
            a=self.call({**DATA,"Sites":DATA["Sites"]+[["C03","Centre",None]]},ai=True)
            self.assertEqual(post.call_count,1)
            self.assertIn("purpose",post.call_args.kwargs["json"]["format"]["required"])
            self.assertEqual(a["context"]["model_title"],"Suivi énergétique des sites")
            self.assertEqual(a["tables"]["Sites"]["reading"]["identifiers"],["Code_Site"])
            r=a["tables"]["Releves"]["reading"]
            self.assertEqual(r["identifiers"],[])
            self.assertIn("Date",r["dimensions"])
            self.assertIn("par site et par mois",r["grain"])

    def test_different_sector(self):
        a=self.call({"Parcelles":[["ID_Parcelle","Commune"],["P1","Nord"],["P2","Sud"]],
                     "Recoltes":[["Code_Parcelle","Jour","Rendement"],["P1","2026-01-03",2],
                               ["P1","2026-02-01",3],["P2","2026-01-03",7]]})
        self.assertIn("Rendement",a["context"]["title"])
        self.assertIn("par parcelle et par jour",a["tables"]["Recoltes"]["unit"]["description"])
