import json
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from openpyxl import Workbook
from backend.app.main import app

TABLES = {
    "Accueil":[["Titre"],["Synthèse"]],
    "Ventes":[["ID_Client","CA","Ville"],["C1",50,"Paris"],["C1",90,"Lyon"],["C2",80,"Paris"]],
    "Clients":[["ID_Client","Segment"],["C1","Pro"],["C2","Public"]],
    "Patients":[["ID_Patient","Age","Service"],["P1",28,"Urgences"],["P2",56,"Urgences"],["P3",41,"Chirurgie"]],
    "Compteurs":[["Site","Consommation_kWh"],["Est",250],["Ouest",110],["Est",80]],
    "Chantiers":[["Projet","Cout_EUR","Statut"],["Atlas",40,"Terminé"],["Nova",70,"En cours"],["Lot C",130,"Terminé"]],
    "Livraisons":[["Transporteur","Etat"],["AA","Livrée"],["BB","Retard"],["AA","Livrée"]],
    "Salariés":[["Equipe","Salaire"],["A",2100],["B",2300],["B",2400]],
    "Parcelles":[["Culture","Surface_m2"],["Blé",450],["Maïs",560]],
    "Recensement":[["Commune","Population"],["Paris",500],["Rouen",120]],
    "Maintenance":[["Machine","Panne","Duree"],["M1","Oui",12],["M2","Non",0],["M3","Oui",8]],
    "Archives":[["Lot","Pigment","Viscosite"],["X","Ocre",45],["Y","Bleu",12],["Z","Ocre",20]],
}
CASES=[
    ("Quel est le chiffre d’affaires total ?",220),
    ("Somme du CA par segment",140),
    ("Combien de clients différents ?",2),
    ("Combien de patients aux Urgences ?",2),
    ("Quel est l’âge moyen des patients ?",125/3),
    ("Combien de patients ont plus de 40 ans ?",2),
    ("Consommation totale par site",330),
    ("Combien de compteurs ont une consommation supérieure à 100 ?",2),
    ("Combien de chantiers terminés ?",2),
    ("Quel est le coût total des chantiers terminés ?",170),
    ("Quel pourcentage de livraisons en retard ?",100/3),
    ("Combien de livraisons livrées ?",2),
    ("Salaire moyen par équipe",2350),
    ("Quelle est la surface totale par culture ?",560),
    ("Quelle est la population totale ?",620),
    ("Combien de machines en panne ?",2),
    ("Viscosité moyenne par pigment",32.5),
    ("Quelle est la viscosité maximale ?",45),
    ("Combien de lots différents ?",3),
]


def make_book(tables):
    out=BytesIO()
    book=Workbook(write_only=True)
    for name,rows in tables.items():
        sheet=book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    book.save(out)
    return out.getvalue()


class BrainTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.primary=dict(list(TABLES.items())[:8])
        cls.raw=make_book(cls.primary)
        cls.extra=make_book({'Accueil':TABLES['Accueil'],**dict(list(TABLES.items())[8:])})
        cls.client=TestClient(app)

    def query(self,message,prev=None):
        d=dict(message=message,worksheet='Accueil')
        if prev:
            d.update(previous_plan=json.dumps(prev['plan']),context_id=prev['context_id'])
        return self.client.post('/api/agent/query',files={'file':('test.xlsx',self.raw)},data=d).json()

    @patch('backend.app.api.questions.requests.post',side_effect=AssertionError('unexpected model call'))
    def test_domains(self,post):
        for i,(question,expected) in enumerate(CASES):
            if i>=13:
                self.raw=self.extra
            with self.subTest(question=question):
                a=self.query(question)
                self.assertAlmostEqual(a['rows'][0]['result'],expected)
                self.assertEqual(a['usage']['api_calls'],0)
                self.assertFalse(a['applied'])

    def test_import(self):
        r=self.client.post('/api/workbooks/analyze',files={'file':('test.xlsx',self.raw)})
        self.assertEqual(r.status_code,200,r.text[:200])
        self.assertEqual(len(r.json()['data_profile']['chat_index']),len(self.primary))
        self.assertIn("8 feuilles",self.query("Résume ce fichier")["overview"][0])

    def test_follow(self):
        a=self.query("Somme de CA")
        b=self.query("Et par ville ?",a)
        self.assertEqual(b["rows"][0]["result"],130)
        self.assertEqual(b["worksheet"],"Ventes")

    @patch('backend.app.api.questions.requests.post',side_effect=AssertionError('unexpected model call'))
    def test_unseen(self,post):
        import random
        import string
        rng=random.Random(274)
        def word():
            return ''.join(rng.choices(string.ascii_lowercase,k=9))
        for _ in range(5):
            measure,group,sheet,x,y=[word() for _ in range(5)]
            records=[[rng.randint(1,600),rng.choice([x,y])] for _ in range(55)]
            self.raw=make_book({"Accueil":TABLES["Accueil"],sheet:[[measure,group],*records]})
            values=[a for a,b in records if b==x]
            for template,answer in [
                (f"Quelle est la moyenne de {measure} pour {x} ?",sum(values)/len(values)),
                (f"Maximum de {measure}",max(a for a,b in records)),
                (f"Combien de {sheet} pour {x} ?",len(values)),
                (f"Total de {measure} par {group}",max(sum(a for a,b in records if b==g) for g in (x,y))),
                (f"Quel pourcentage de {sheet} pour {x} ?",100*len(values)/len(records))
            ]:
                with self.subTest(question=template):
                    result=self.query(template)
                    self.assertAlmostEqual(result['rows'][0]['result'],answer)
                    self.assertEqual(result['worksheet'],sheet)

    def test_ambiguous_measure(self):
        self.raw=make_book({"Accueil":TABLES["Accueil"],"A":[["Prix"],[4]],"B":[["Prix"],[8]]})
        self.assertIn("Quelle feuille",self.query("Prix moyen")['detail'])

    def test_missing_join(self):
        self.raw=make_book({"Accueil":TABLES["Accueil"],"Ventes":TABLES["Ventes"],
                            "Clients":[["ID_Client","Segment"],["C1","A"],["C1","B"]]})
        import requests
        with patch("backend.app.api.questions.requests.post",side_effect=requests.ConnectionError):
            self.assertIn("detail",self.query("Somme du CA par segment"))

    def test_dashboard_label_is_not_a_category(self):
        self.raw=make_book({"Accueil":[["Synthèse"],["Taux de réussite"],[0.5]],
                            "Dossiers":[["Statut_Academique"],["Admis"],["Ajourné"]]})
        a=self.query("Quel est le taux de réussite ?")
        self.assertEqual(a["worksheet"],"Dossiers")
        self.assertEqual(a["rows"][0]["result"],50)

    def test_formula_link(self):
        self.raw=make_book({"Accueil":TABLES["Accueil"],
            "Produits":[["ID_Produit","Prix"],["P1",10],["P2",15]],
            "Commandes":[["ID_Produit","Quantite","Prix","Montant"],
                ["P1",3,"=INDEX(Produits!$B$2:$B$3, MATCH(A2, Produits!$A$2:$A$3, 0))","=B2*C2"],
                ["P2",2,"=INDEX(Produits!$B$2:$B$3, MATCH(A3, Produits!$A$2:$A$3, 0))","=B3*C3"]]})
        a=self.query("Somme de Montant")
        self.assertEqual(a["rows"][0]["result"],60)
