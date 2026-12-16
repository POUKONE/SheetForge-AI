from unittest import TestCase
from unittest.mock import patch
from backend.tests.test_conversation import ConversationTests as _Conversation


class ChatPlus(TestCase):
    query = _Conversation.query

    def setUp(self):
        from openpyxl import Workbook
        from io import BytesIO
        f = Workbook()
        f.active.title = "Ventes"
        for row in [["Ville","Montant","Canal"],["Paris",20,"En ligne"],["Lyon",18,"En ligne"],
                    ["Lyon",12,"Boutique"],["Paris",15,"Boutique"],["Cergy",10,"En ligne"]]:
            f.active.append(row)
        out = BytesIO()
        f.save(out)
        self.raw = out.getvalue()

    def test_compare(self):
        r = self.query("Compare le chiffre d’affaires de Paris et Lyon").json()
        self.assertIn("écart avec Lyon est de 5",r["insight"])
        self.assertEqual(len(r["rows"]),2)
        r = self.query("Et en ligne ?",r).json()
        self.assertEqual([x["result"] for x in r["rows"]],[20,18])

    def test_combined(self):
        r = self.query("Quel est le montant des ventes en ligne à Paris ?").json()
        self.assertEqual(r["rows"][0]["result"],20)
        r = self.query("Et à Lyon ?",r).json()
        self.assertEqual(r["rows"][0]["result"],18)

    def test_summary(self):
        self.assertIn("5 lignes", self.query("Résume cette feuille").json()["overview"][0])

    def test_ranking(self):
        r = self.query("Top 2 des Ville par somme de Montant").json()
        self.assertEqual([x["result"] for x in r["rows"]],[35,30])

    def test_unavailable(self):
        self.assertEqual(self.query("Quel est mon bénéfice net ?").status_code,422)

    @patch("backend.app.api.questions.requests.post")
    def test_bad_count(self,post):
        post.return_value.json.return_value = {"message":{"content":'{"operation":"count"}'}}
        self.assertEqual(self.query("Quel est mon panier moyen ?").status_code,422)

    @patch("backend.app.api.questions.requests.post")
    def test_multi_predicates(self,post):
        post.return_value.json.return_value = {"message":{"content":'{"operation":"sum","column":"Montant","filters":[{"column":"Ville","comparison":"=","value":"Paris"},{"column":"Montant","comparison":">","value":15}]}'}}
        result = self.query("Total pour Paris pour les montants supérieurs à 15").json()
        self.assertEqual(result["rows"][0]["result"],20)

del _Conversation
