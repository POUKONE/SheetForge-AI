import json
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock,patch
from fastapi.testclient import TestClient
from openpyxl import Workbook
from backend.app.api.questions import catalog
from backend.app.main import app
from backend.app.services.measures import MissingMeasure,check,requested,thresholds

DEMO=Path(__file__).resolve().parents[2]/"frontend/public/demo/SheetForge_Demo_V6.xlsx"


def book(**sheets):
    wb=Workbook()
    wb.remove(wb.active)
    for name,rows in sheets.items():
        ws=wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    out=BytesIO()
    wb.save(out)
    return out.getvalue()


SALES=book(Ventes=[["ID_Client","Ville","Produit","Montant","Quantite","Prix_Unitaire"],
                   ["C1","Paris","Clavier",20,2,10],["C2","Lyon","Souris",30,3,10],["C1","Paris","Souris",40,4,10]])
STAFF=book(Employes=[["Matricule","Service","Salaire_Brut_EUR"],["E1","RH",2000],["E2","IT",3000]],
           Absences=[["Matricule","Motif","Duree_Jours"],["E1","Maladie",2],["E2","Congé",5]])
SENSORS=book(Mesures=[["Capteur","Valeur"],["Pression",2],["Debit",7],["Pression",4]])
UTILITIES=book(Suivi=[["Mois","CA","kWh","Temp"],["janvier",10,5,18],["fevrier",12,6,19]])


class NamedMeasure(TestCase):
    """The column proposed by the model is compared with the measure named in the question."""

    def verdict(self,raw,sheet,column,question):
        check(question,catalog("a.xlsx",raw,header_row=1),[(sheet,column)],requested(question))

    def test_synonyms_accepted(self):
        for raw,sheet,column,question in [
            (UTILITIES,"Suivi","CA","Quel est le chiffre d’affaires total ?"),
            (UTILITIES,"Suivi","kWh","Quelle est la consommation d’électricité totale ?"),
            (UTILITIES,"Suivi","Temp","Température maximale"),
            (SALES,"Ventes","Montant","Quel est le chiffre d’affaires total ?"),
            (SALES,"Ventes","Montant","Quel est mon panier moyen ?"),
            (SALES,"Ventes","Montant","Quelle est la recette totale de Lyon ?"),
            (SALES,"Ventes","Montant","What is the average sale?"),
            (SALES,"Ventes","Montant","Quelle ville a le total le plus élevé ?"),
            (SALES,"Ventes","Montant","Quelle est la plus grande commande ?"),
            (SALES,"Ventes","Montant","Somme totale pour le Clavier"),
            (SALES,"Ventes","Montant","Quel est le montnat moyen ?"),
            (SALES,"Ventes","Montant","Donne la somme puis la moyenne des ventes"),
            (SALES,"Ventes","Montant","Quel est le total pour tous les clients ?"),
            (SALES,"Ventes","Montant","Pouvez-vous nous donner la moyenne sans les vides ?"),
            (SALES,"Ventes","Montant","Quel total avons-nous réalisé ?"),
            (SALES,"Ventes","Prix_Unitaire","Quel est le tarif moyen par produit ?"),
            (SALES,"Ventes","Quantite","Quel volume total de souris ?"),
            (STAFF,"Employes","Salaire_Brut_EUR","Quelle est la rémunération moyenne par service ?"),
            (STAFF,"Employes","Salaire_Brut_EUR","Quelle est la masse salariale totale ?"),
            (STAFF,"Absences","Duree_Jours","Nombre total de jours d’absence"),
            (SENSORS,"Mesures","Valeur","Quelle est la pression moyenne ?"),
        ]:
            with self.subTest(question=question):
                self.verdict(raw,sheet,column,question)

    def test_absent_refused(self):
        for raw,sheet,column,question,term in [
            (SALES,"Ventes","Montant","Quelle est la remise moyenne ?","remise"),
            (SALES,"Ventes","Montant","Quel est le stock total ?","stock"),
            (SALES,"Ventes","Montant","Quel est le poids moyen des ventes ?","poids"),
            (SALES,"Ventes","Montant","Quelle est la température la plus haute ?","température"),
            (SALES,"Ventes","Montant","What is the average weight?","weight"),
            (SALES,"Ventes","Montant","Moyenne poids par ville","poids"),
            (STAFF,"Employes","Salaire_Brut_EUR","Quelle est la prime moyenne ?","prime"),
            (UTILITIES,"Suivi","Temp","Quelle est l’humidité moyenne et la température moyenne ?","humidité"),
        ]:
            with self.subTest(question=question):
                with self.assertRaises(MissingMeasure) as caught:
                    self.verdict(raw,sheet,column,question)
                self.assertIn("« "+term+" »",str(caught.exception))
                self.assertIn(column,str(caught.exception))

    def test_other_column_is_not_absent(self):
        with self.assertRaises(ValueError) as caught:
            self.verdict(SALES,"Ventes","Montant","Quelle est la quantité moyenne ?")
        self.assertNotIsInstance(caught.exception,MissingMeasure)

    def test_grouping_column(self):
        raw=book(Suivi=[["Mois","CA"],[1,10],[2,12]])
        check("Quel est le mois le plus élevé ?",catalog("a.xlsx",raw,header_row=1),[("Suivi","CA")],
              requested("Quel est le mois le plus élevé ?"),{"Mois"})

    def test_threshold(self):
        sheets=catalog("a.xlsx",SALES,header_row=1)
        for question in ("Combien de ventes ont un poids supérieur à 25 ?","Combien de ventes dépassent 25 de poids ?"):
            with self.subTest(question=question),self.assertRaises(MissingMeasure):
                check(question,sheets,[("Ventes","Montant")],thresholds(question))
        for question in ("Combien de ventes dépassent 25 ?","Combien de montants supérieurs à 25 ?","Combien de ventes de plus de 25 euros ?"):
            with self.subTest(question=question):
                check(question,sheets,[("Ventes","Montant")],thresholds(question))


def step(operation,column=None,filters=(),group=None):
    return dict(source_sheet="Releves",operation=operation,column=column,group_by=group,
                filters=[dict(column=c,comparison=o,value=v) for c,o,v in filters])


def reply(content):
    r=Mock(status_code=200)
    r.json.return_value={"message":{"content":json.dumps(content)},"prompt_eval_count":10,"eval_count":5}
    return r


class DemoWorkbook(TestCase):
    """Full route, with a model that proposes a wrong column."""

    def setUp(self):
        self.client=TestClient(app)
        self.raw=DEMO.read_bytes()

    def ask(self,question,**data):
        return self.client.post("/api/agent/query",files={"file":("demo.xlsx",self.raw)},
                                data={"message":question,"mode":"auto","interactive":"true","conversation":"true",
                                      "discovery_mode":"hybrid","header_row":1,**data})

    def assertAbsent(self,answer):
        self.assertIn("Je ne trouve pas « pression »",answer["overview"][0])
        self.assertIn("Energie, Temperature",answer["overview"][0])
        self.assertNotIn("18.25",json.dumps(answer))
        self.assertFalse(answer.get("rows"))

    @patch("backend.app.agents.qwen_analysis.requests.post")
    def test_pressure(self,post):
        post.return_value=reply({"steps":[step("avg","Temperature")]})
        a=self.ask("Quelle est la pression moyenne des relevés ?").json()
        self.assertAbsent(a)
        # The answer is certain, so the model is not asked again.
        self.assertEqual(post.call_count,1)
        self.assertEqual((a["usage"]["api_calls"],a["usage"]["total_tokens"]),(1,15))
        self.assertEqual(self.ask("Quelle est la pression moyenne ?",interactive="false").status_code,422)

    @patch("backend.app.agents.qwen_analysis.requests.post")
    def test_model_asks_for_clarification(self,post):
        post.return_value=reply({"steps":[step("clarify")]})
        self.assertAbsent(self.ask("Quelle est la pression moyenne des relevés ?").json())

    @patch("backend.app.agents.qwen_analysis.requests.post")
    def test_threshold(self,post):
        post.return_value=reply({"steps":[step("count",filters=[("Temperature",">",16)])]})
        self.assertAbsent(self.ask("Combien de relevés ont une pression supérieure à 16 ?").json())

    @patch("backend.app.agents.qwen_analysis.requests.post")
    def test_wrong_column_is_repaired(self,post):
        post.side_effect=[reply({"steps":[step("avg","Temperature")]}),reply({"steps":[step("avg","Energie")]})]
        a=self.ask("Quelle est l’énergie moyenne observée au juste ?").json()
        self.assertEqual(a["rows"][0]["result"],27.5)
        self.assertIn("Energie",post.call_args.kwargs["json"]["messages"][-1]["content"])

    @patch("backend.app.agents.qwen_analysis.requests.post")
    def test_present_measure(self,post):
        post.return_value=reply({"steps":[step("avg","Temperature")]})
        a=self.ask("Donne-moi la température moyenne de tous les relevés").json()
        self.assertEqual(a["rows"][0]["result"],18.25)

    @patch("backend.app.api.questions.requests.post")
    def test_legacy_planner(self,post):
        post.return_value=reply(dict(operation="avg",column="Temperature"))
        r=self.client.post("/api/agent/query",files={"file":("demo.xlsx",self.raw)},
                           data={"message":"Quelle est la pression moyenne ?","worksheet":"Releves","header_row":1})
        self.assertEqual(r.status_code,422)
        self.assertIn("« pression »",r.json()["detail"])

    @patch("backend.app.agents.context_model.requests.post")
    def test_studies(self,post):
        for operation,question in [("trend","Quelle est l’évolution mensuelle de la pression ?"),
                                   ("contributions","Pourquoi la pression baisse-t-elle entre janvier et février ?"),
                                   ("correlation","Y a-t-il une corrélation entre la pression et la température ?")]:
            with self.subTest(question=question):
                post.return_value=reply(dict(operation=operation,sheet="Releves",measure="Temperature",group="Site_ID",time="Date",
                                             aggregate="sum" if operation=="contributions" else "mean",
                                             other="Energie" if operation=="correlation" else ""))
                self.assertAbsent(self.ask(question).json())

    def test_general_check(self):
        a=self.ask("Détecte les anomalies de pression").json()
        self.assertAbsent(a)
        self.assertGreater(len(a["overview"]),1)
        self.assertNotIn("Je ne trouve pas",str(self.ask("Détecte les anomalies").json()["overview"]))
