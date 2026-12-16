from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_workbook_brain import BrainTests as Base, TABLES, make_book
from backend.app.services.reasoning import verify
from backend.app.services.query_engine import Plan


class ReasonTests(TestCase):
    query=Base.query

    def setUp(self):
        self.client=TestClient(app)
        self.raw=make_book({k:TABLES[k] for k in ['Accueil','Ventes','Clients','Patients','Chantiers','Livraisons','Salariés','Compteurs']})
        guard=patch('backend.app.api.questions.requests.post',side_effect=AssertionError('unexpected model call'))
        guard.start()
        self.addCleanup(guard.stop)

    def test_multi(self):
        a=self.query("Peux-tu me donner la somme et la moyenne de CA par Ville ?")
        self.assertIn("Paris — somme 130 · moyenne 65",a['overview'])

    def test_median(self):
        a=self.query("Quelle est la médiane des salaires ?")
        self.assertIn('2 300',a['overview'][0])

    def test_distribution(self):
        a=self.query("Quelles sont les villes ?")
        self.assertIn('Paris — 2 (66,67 %)',a['overview'])

    def test_compare_to_weighted(self):
        a=self.query("Compare Salaire par Equipe à la moyenne globale")
        self.assertIn('2 266,67',a['overview'][0])
        self.assertIn('+83,33',a['overview'][1])

    def test_relation(self):
        self.raw=make_book({'Accueil':TABLES['Accueil'],'Sites':[['Puissance','Charge'],[2,6],[1,3],[3,9],[None,55]]})
        a=self.query('Y a-t-il une corrélation entre Puissance et Charge ?')
        self.assertIn('1.0000',a['overview'][0])
        self.assertIn('1 lignes',a['overview'][1])

    def test_no_correlation_constant(self):
        self.raw=make_book({'Accueil':TABLES['Accueil'],'Sites':[['Puissance','Charge'],[2,6],[2,3],[2,9]]})
        self.assertIn('constante',self.query('Corrélation entre Puissance et Charge')['detail'])

    def test_followup(self):
        a=self.query("Combien de chantiers achevés ?")
        self.assertEqual(a['matched'],2)
        b=self.query("Et en pourcentage ?",a)
        self.assertAlmostEqual(b['rows'][0]['result'],200/3)

    def test_ambiguity(self):
        self.raw=make_book({'Accueil':TABLES['Accueil'],'Etudiants':[['ID_Etudiant','Moyenne_Generale'],['A',12],['B',9]]})
        self.assertEqual(len(self.query("Combien d'étudiants n'ont pas eu la moyenne ?")['choices']),2)

    def test_readonly(self):
        self.assertFalse(self.query("Supprime toutes les lignes")['applied'])

    def test_model_guard(self):
        for q in ["Combien de patients de plus de 25 ans ?", "Quel pourcentage de patients ?", "Combien de patients par service ?"]:
            with self.assertRaises(ValueError):
                verify(q,Plan(operation='count'))

del Base
