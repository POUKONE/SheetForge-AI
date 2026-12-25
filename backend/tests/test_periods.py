from datetime import datetime
from json import dumps
from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.services.periods import parse
from backend.tests.test_measures import DEMO,book,reply

POST="backend.app.agents.qwen_analysis.requests.post"
DATES=book(Ventes=[["Date","Ville","Montant"],[datetime(2025,1,3),"Paris",10],[datetime(2025,2,3),"Lyon",20],
                   [datetime(2026,1,5),"Paris",40],[datetime(2026,2,9),"Lyon",80],[datetime(2026,2,20),"Paris",160]])
NAMED=book(Suivi=[["Mois","Annee","Budget"],["Janvier",2025,10],["Février",2025,20],["Janvier",2026,40]])
NUMBERS=book(Suivi=[["Mois","Budget"],[1,10],[2,20],[3,40]])


class Reading(TestCase):
    def test_periods(self):
        for question,expected in [
            ("Total en janvier 2026",[(2026,1,None)]),("Total du mois de février",[(None,2,None)]),
            ("Total en févr. 2026",[(2026,2,None)]),("Total 01/2026",[(2026,1,None)]),("Total 2026-01",[(2026,1,None)]),
            ("Le 1er janvier 2026",[(2026,1,1)]),("Le 15/01/2026",[(2026,1,15)]),("Total in January",[(None,1,None)]),
            ("Total en 2025",[(2025,None,None)]),("Ventes de 2025",[(2025,None,None)]),
            ("janvier et mars 2026",[(2026,1,None),(2026,3,None)]),("Total juillet-août",[(None,7,None),(None,8,None)]),
        ]:
            with self.subTest(question=question):
                found,odd=parse(question)
                self.assertEqual(([x[:3] for x in found],odd),(expected,None))

    def test_not_a_period(self):
        for question in ("Combien de commandes de plus de 2025 euros ?","Montant supérieur à 2000","Prix de 2000 €",
                         "commande CMD-2026-01","sept clients","Total par mois","évolution mensuelle","la dernière commande"):
            with self.subTest(question=question):
                self.assertEqual(parse(question),([],None))

    def test_not_a_single_period(self):
        for question in ("depuis janvier","avant mars 2026","hors janvier","mi-janvier","fin janvier","le mois dernier",
                         "cette année","premier trimestre","T1 2026","depuis 2024"):
            with self.subTest(question=question):
                self.assertTrue(parse(question)[1])


class Enforced(TestCase):
    """Full route. The model forgets the period or proposes a wrong one."""

    def setUp(self):
        self.client=TestClient(app)

    def ask(self,raw,question,sheet,operation,column=None,filters=(),group=None,**data):
        step=dict(source_sheet=sheet,operation=operation,column=column,group_by=group,
                  filters=[dict(column=c,comparison=o,value=v) for c,o,v in filters])
        with patch(POST,return_value=reply({"steps":[step]})):
            return self.client.post("/api/agent/query",files={"file":("a.xlsx",raw)},data={
                "message":question,"mode":"auto","interactive":"true","conversation":"true",
                "discovery_mode":"hybrid","header_row":1,**data}).json()

    def demo(self,question,**kw):
        return self.ask(DEMO.read_bytes(),question,"Releves","avg","Temperature",**kw)

    def assertRefused(self,answer,*words):
        self.assertFalse(answer.get("rows"),answer.get("label"))
        for word in words:
            self.assertIn(word,answer["overview"][0])

    def test_month_applied(self):
        for question in ("Quelle est la température moyenne en janvier 2026 ?","Donne-moi la température moyenne relevée en janvier",
                         "Quelle chaleur moyenne a-t-on observée en janvier 2026 ?","What was the average temperature in January?"):
            with self.subTest(question=question):
                a=self.demo(question)
                self.assertEqual(a["rows"][0]["result"],19.5)
                self.assertIn("2026-01",a["label"])

    def test_wrong_month_replaced(self):
        self.assertEqual(self.demo("Donne-moi la température moyenne relevée en janvier",filters=[("Date","=","2026-02")])["rows"][0]["result"],19.5)

    def test_invented_month_refused(self):
        self.assertRefused(self.demo("Donne-moi la température moyenne de tous les relevés",filters=[("Date","=","2026-01")]))

    def test_absent_or_unclear(self):
        self.assertRefused(self.demo("Donne-moi la température moyenne relevée en mars"),"mars","2026-01, 2026-02")
        self.assertRefused(self.demo("Donne-moi la température moyenne relevée en 2025"),"2025")
        for question,word in [("Donne-moi la température moyenne relevée depuis février","« depuis février »"),
                              ("Donne-moi la température moyenne relevée de janvier à février","janvier et février"),
                              ("Donne-moi la température moyenne relevée le mois dernier","« mois dernier »")]:
            with self.subTest(question=question):
                self.assertRefused(self.demo(question),word)

    def test_count_group_and_rate(self):
        raw=DEMO.read_bytes()
        self.assertEqual(self.ask(raw,"Combien de relevés a-t-on faits en janvier 2026 ?","Releves","count")["rows"][0]["result"],2)
        rows=self.demo("Donne-moi la température moyenne par site en janvier",group="Site_ID")["rows"]
        self.assertEqual({r["group"]:r["result"] for r in rows},{"A01":18,"B02":21})
        a=self.ask(raw,"Quel pourcentage de relevés est au-dessus en janvier 2026 ?","Releves","rate",filters=[("Alerte","=","Au-dessus")])
        self.assertEqual((a["rows"][0]["result"],a["rows"][0]["rows"]),(50,2))

    def test_excel_dates(self):
        ask=lambda q,**kw:self.ask(DATES,q,"Ventes","sum","Montant",**kw)
        self.assertEqual(ask("Quel montant total a-t-on réalisé en février 2026 ?")["rows"][0]["result"],240)
        # One day proposed by the model does not stand for the whole month.
        self.assertEqual(ask("Quel montant total a-t-on réalisé en février 2026 ?",filters=[("Date","=","2026-02-09 00:00:00")])["rows"][0]["result"],240)
        self.assertEqual(ask("Quel montant total a-t-on réalisé le 9 février 2026 ?")["rows"][0]["result"],80)
        self.assertEqual(ask("Somme de Montant en février 2026")["rows"][0]["result"],240)
        self.assertEqual(ask("Quel montant total a-t-on réalisé en 2025 ?")["rows"][0]["result"],30)
        self.assertRefused(ask("Quel montant total a-t-on réalisé en février ?"),"2025, 2026")

    def test_follow_up(self):
        first=self.ask(DATES,"Quel montant total a-t-on réalisé en 2025 ?","Ventes","sum","Montant")
        a=self.ask(DATES,"Et la moyenne ?","Ventes","sum","Montant",previous_plan=dumps(first["plan"]),context_id=first["context_id"])
        self.assertEqual(a["rows"][0]["result"],15)

    def test_month_columns(self):
        ask=lambda raw,q,**kw:self.ask(raw,q,"Suivi","sum","Budget",**kw)
        self.assertEqual(ask(NAMED,"Quel budget total a-t-on eu en janvier 2026 ?")["rows"][0]["result"],40)
        self.assertRefused(ask(NAMED,"Quel budget total a-t-on eu en janvier ?"),"2025, 2026")
        self.assertRefused(ask(NAMED,"Quel budget total a-t-on eu en mars 2026 ?"),"mars 2026")
        for filters in ([],[("Mois","=",2)]):
            self.assertEqual(ask(NUMBERS,"Quel budget total a-t-on eu en février ?",filters=filters)["rows"][0]["result"],20)
        self.assertRefused(ask(NUMBERS,"Quel budget total a-t-on eu en février 2026 ?"),"sans leur année")

    def test_one_column_or_sheet_per_month(self):
        wide=book(Budget=[["Poste","Janvier","Fevrier"],["Loyer",10,20],["Paie",30,40]])
        self.assertEqual(self.ask(wide,"Quel total a-t-on dépensé en janvier ?","Budget","sum","Janvier")["rows"][0]["result"],40)
        self.assertRefused(self.ask(wide,"Quel total a-t-on dépensé en janvier ?","Budget","sum","Fevrier"))
        tabs=book(Janvier=[["Poste","Budget"],["Loyer",10]],Fevrier=[["Poste","Budget"],["Loyer",20]])
        self.assertEqual(self.ask(tabs,"Quel budget total a-t-on eu en janvier ?","Janvier","sum","Budget")["rows"][0]["result"],10)
        self.assertRefused(self.ask(tabs,"Quel budget total a-t-on eu en janvier ?","Fevrier","sum","Budget"))

    def test_choice_of_date(self):
        raw=book(Commandes=[["Date_Commande","Date_Livraison","Montant"],["2026-01-05","2026-02-01",10],["2026-02-05","2026-02-09",20]])
        self.assertRefused(self.ask(raw,"Quel montant total a-t-on eu en février ?","Commandes","sum","Montant"),"Date_Commande, Date_Livraison")
        self.assertEqual(self.ask(raw,"Quel montant total livré en février ?","Commandes","sum","Montant")["rows"][0]["result"],30)

    def test_linked_date(self):
        raw=book(Commandes=[["ID_Commande","Date"],["C1","2026-01-03"],["C2","2026-02-03"]],
                 Lignes=[["Rang","ID_Commande","Montant"],[1,"C1",10],[2,"C2",20],[3,"C2",40]])
        self.assertEqual(self.ask(raw,"Quel montant total a-t-on réalisé en février ?","Lignes","sum","Montant")["rows"][0]["result"],60)

    def test_no_date_or_unreadable(self):
        self.assertRefused(self.ask(book(Stocks=[["Article","Budget"],["Vis",10],["Clou",20]]),
                                    "Quel budget total a-t-on eu en janvier ?","Stocks","sum","Budget"),"aucune date")
        raw=book(Ventes=[["Date","Montant"],*[[datetime(2026,1,i),10] for i in range(1,10)],["inconnue",500]])
        a=self.ask(raw,"Quel montant total a-t-on réalisé en janvier ?","Ventes","sum","Montant")
        self.assertEqual(a["rows"][0]["result"],90)
        self.assertIn("1 ligne sans date lisible",a["insight"])

    def test_other_routes(self):
        raw=DEMO.read_bytes()
        self.assertIn("toutes les dates",self.demo("Détecte les anomalies en janvier")["overview"][0])
        # The record search used to total every month.
        a=self.ask(raw,"Énergie totale de A01 en janvier 2026","Releves","sum","Energie")
        self.assertNotIn("70",str(a["overview"]))
        with patch("backend.app.api.questions.requests.post",return_value=reply(dict(operation="avg",column="Temperature"))):
            r=self.client.post("/api/agent/query",files={"file":("demo.xlsx",raw)},
                               data={"message":"Quelle est la température moyenne en janvier ?","worksheet":"Releves","header_row":1})
        self.assertEqual(r.json()["rows"][0]["result"],19.5)

    def test_two_months_in_a_study(self):
        for question,expected in [("Pourquoi l’énergie baisse-t-elle entre janvier et février par région ?","De 2026-01 à 2026-02"),
                                  ("Quelle est l’évolution de l’énergie entre janvier 2026 et février 2026 ?","De 2026-01 à 2026-02"),
                                  ("Quelle est l’évolution de l’énergie entre janvier et mars ?","Précise deux mois")]:
            with self.subTest(question=question),patch("backend.app.agents.context_model.requests.post",side_effect=ConnectionError):
                a=self.demo(question,discovery_mode="local")
                self.assertIn(expected,a["overview"][0])
        a=self.demo("Compare l’énergie par région en janvier",discovery_mode="local")
        self.assertIn("période isolée",a["overview"][0])
