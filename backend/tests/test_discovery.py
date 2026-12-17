import json
from unittest import TestCase
from unittest.mock import patch,Mock
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_workbook_brain import make_book

DATA={
 "Sites":[["Code_Site","Region","Email"],["A01","Nord","secret@local.fr"],["B02","Sud","secret@local.fr"]],
 "Releves":[["Site_ID","Date","Energie","Temperature","Alerte"],
 ["A01","2026-01",50,25,'=IF(C2>30,"haut","bas")'],["B02","2026-01",30,15,'=IF(C3>30,"haut","bas")'],
 ["A01","2026-02",20,10,'=IF(C4>30,"haut","bas")'],["B02","2026-02",10,5,'=IF(C5>30,"haut","bas")']]
}


def reply(data):
    response=Mock(status_code=200)
    response.json.return_value={"prompt_eval_count":17,"eval_count":11,"message":{"content":json.dumps(data)}}
    return response


class V5Tests(TestCase):
    def setUp(self):
        self.api=TestClient(app)
        self.addCleanup(self.api.close)
        self.raw=make_book(DATA)

    def call(self,path="query",raw=None,expected=200,**fields):
        r=self.api.post("/api/agent/"+path,files={"file":("a.xlsx",raw or self.raw)},data=fields)
        self.assertEqual(r.status_code,expected,r.text[:300])
        return r.json()

    def ask(self,q,prior=None,hybrid=False,**fields):
        if prior:
            fields.update(previous_study=json.dumps(prior["study"]),context_id=prior["context_id"])
        return self.call(message=q,discovery_mode="hybrid" if hybrid else "local",**fields)

    def test_profile(self):
        a=self.call("discover",use_ai=False)
        self.assertEqual(a["links"][0]["status"],"verified")
        self.assertNotIn("secret@",str(a))
        self.assertEqual(a["tables"]["Releves"]["rules"][0]["rows"],4)
        self.assertEqual(a["tables"]["Releves"]["columns"]["Energie"]["range"],[10,50])

    def test_partial(self):
        a=self.call("discover",use_ai=False,raw=make_book({**DATA,"Sites":DATA["Sites"][:2]}))
        self.assertEqual(a["links"][0]["status"],"review")

    def test_ambiguous(self):
        a=self.call("discover",use_ai=False,raw=make_book({**DATA,"Copie":DATA["Sites"]}))
        self.assertFalse(any(x["status"]=="verified" for x in a["links"]))

    def test_population(self):
        a=self.ask("Compare l’énergie moyenne par région")
        self.assertIn("Nord · 35",str(a))
        self.assertIn("Sud · 20",str(a))
        self.assertIn("Sites.Code_Site",str(a))

    def test_entity(self):
        a=self.ask("Fiche A01")
        self.assertEqual(a["focus"],dict(sheet="Sites",row=2))
        self.assertIn("2 lignes liées",str(a))
        self.assertNotIn("secret@",str(a))

    def test_correlation(self):
        a=self.ask("Corrélation entre énergie et température")
        self.assertIn("1.0000",str(a))
        self.assertIn("causalité",str(a))

    def test_contributions(self):
        a=self.ask("Pourquoi cette baisse d'énergie par région ?")
        self.assertIn("Nord · -30 (60 %",str(a))
        self.assertIn("Sud · -20 (40 %",str(a))

    def test_context(self):
        a=self.ask("Tendance de l'énergie")
        self.assertIn("80 → 30",str(a))
        b=self.ask("Et par région ?",a)
        self.assertIn("Nord · -30",str(b))
        self.ask("Et par région ?",a,raw=make_book({"Autre":[["Ville"],["Paris"]]}),expected=409)

    def test_anomaly(self):
        a=self.ask("Valeurs atypiques de Vibrations",raw=make_book({"Mesures":[["Vibrations"]]+[[x] for x in [2,3,4,5,6,7,90]]}))
        self.assertIn("ligne 8 · 90",str(a))

    def test_simulation(self):
        a=self.ask("Simule énergie >= 30")
        self.assertIn("2 lignes sur 4",str(a))
        self.assertTrue(a["requires_human_review"])
        self.assertFalse(a["applied"])
        self.assertEqual(self.ask("Simule un seuil d'énergie")["kind"],"clarify")

    def test_model_pipeline(self):
        def read(n):
            return dict(sheet=n,domain="Réseau",entity="Site",grain="Une mesure",identifiers=["XX"],
                        dimensions=["Region"],indicators=["Energie","Invente"],relations=["Fake"],rules=["E2"])
        outputs=[reply({"sheets":[read("Sites"),read("Releves")]}),
                 reply(dict(operation="compare",sheet="Releves",measure="Energie",group="Region",aggregate="mean")),
                 reply(dict(lead=1,evidence=[2,900],check="Les capteurs sont-ils comparables ?"))]
        with patch("backend.app.agents.context_model.requests.post",side_effect=outputs) as model:
            r=self.call("discover",use_ai=True)
            self.assertEqual(r["tables"]["Releves"]["reading"]["indicators"],["Energie"])
            a=self.ask("Compare l'énergie moyenne par région",hybrid=True)
            self.assertEqual(a["usage"]["api_calls"],2)
            self.assertEqual(a["usage"]["total_tokens"],56)
            self.assertIn("Les capteurs",str(a))
            self.assertIn("Réseau",model.call_args_list[1].kwargs["json"]["messages"][1]["content"])
            self.assertNotIn("secret@",str(model.call_args_list))

    def test_reject_invented(self):
        with patch("backend.app.agents.context_model.requests.post",return_value=reply({"operation":"delete"})):
            a=self.ask("Simule énergie > 20",hybrid=True)
            self.assertIn("2 lignes sur 4",str(a))
            self.assertFalse(a["applied"])
            self.assertEqual(a["usage"]["api_calls"],1)

    def test_synthetic_domains(self):
        for sheet,m,g in [("Parcelles","Rendement","Culture"),("Chantiers","Duree","Equipe"),
                           ("Visites","Attente","Service"),("Logements","Surface","Commune"),
                           ("Machines","Vibrations","Atelier"),("Releves","Energie","Region")]:
            with self.subTest(sheet=sheet):
                raw=make_book({sheet:[[m,g,"Date"],[20,"Alpha","2026-01"],[40,"Beta","2026-01"],
                                      [10,"Alpha","2026-02"],[10,"Beta","2026-02"]]})
                a=self.ask(f"Compare {m} moyen par {g}",raw=raw)
                self.assertIn("Beta · 25",str(a))
                b=self.ask(f"Explique la baisse de {m} par {g}",raw=raw)
                self.assertIn("Beta · -30 (75 %",str(b))

    def test_unavailable_model(self):
        import requests
        with patch("backend.app.agents.context_model.requests.post",side_effect=requests.ConnectionError):
            a=self.ask("Compare l'énergie moyenne par région",hybrid=True)
            self.assertIn("Nord · 35",str(a))
            self.assertIn("indisponible",str(a))
            self.assertEqual(a["usage"]["api_calls"],1)
