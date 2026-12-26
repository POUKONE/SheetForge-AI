"""Generated apps show « Lyon » instead of « M01 », while the stored codes stay the same."""
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from openpyxl import load_workbook

from backend.app.services.names import labels, naming
from backend.tests import test_apps
from backend.tests.test_workbook_brain import make_book


def field(name,kind="text"):
    return dict(name=name,kind=kind,formula=False)


class Names(test_apps.TestCase):
    setUp_apps=test_apps.Apps.setUp
    generate=test_apps.Apps.generate
    rows=test_apps.Apps.rows
    write=test_apps.Apps.write

    def setUp(self):
        self.setUp_apps()
        self.book=make_book({
            "Magasins":[["Code_Magasin","Magasin","Nom_Responsable"],["M01","Lyon","Zoé Petit"],["M02","Paris","Ali Morel"],["M03","Brest","Eva Roy"]],
            "Clients":[["ID_Client","Nom_Client"],["C1","Marc Roux"],["C2","Marc Roux"],["C3","Lina Faure"]],
            "Ventes":[["Num_Vente","Code_Magasin","ID_Client","Date","Montant"],
                      ["V1","M01","C1","2026-01-05",100],["V2","M02","C2","2026-01-06",50],
                      ["V3","M01","C3","2026-02-07",300],["V4","M03","C1","2026-02-08",20]]})
        self.plan["modules"]=[
            dict(sheet="Magasins",title="Magasins",fields=["Code_Magasin","Magasin"],editable=True),
            dict(sheet="Clients",title="Clients",fields=["ID_Client","Nom_Client"]),
            dict(sheet="Ventes",title="Ventes",fields=["Num_Vente","Code_Magasin","ID_Client","Date","Montant"],
                 measure="Montant",agg="sum",group="Code_Magasin",editable=True)]

    def explore(self,**opts):
        body=dict(index=2,version=1,measure="Montant",group="Code_Magasin",date="Date",agg="sum")
        r=self.c.post(self.url+"explore",json={**body,**opts})
        self.assertEqual(r.status_code,200,r.text[:300])
        return r.json()

    def test_dashboard(self):
        self.generate()
        r=self.rows(2)
        self.assertEqual({b["name"]:b["value"] for b in r["bars"]},{"Lyon":400,"Paris":50,"Brest":20})
        self.assertEqual({d["name"]:d["count"] for d in r["dashboard"]["distribution"]},{"Lyon":2,"Paris":1,"Brest":1})
        self.assertNotIn("M01",str(r["dashboard"]["breakdown"]))
        # The filter and the rows keep the codes, listed in the order of the names.
        self.assertEqual(r["options"],["M03","M01","M02"])
        self.assertEqual(r["names"]["Code_Magasin"],{"M01":"Lyon","M02":"Paris","M03":"Brest"})
        self.assertEqual(r["rows"][0]["values"][1],"M01")
        self.assertEqual(self.rows(2,category="M01")["value"],400)

    def test_search_and_sort(self):
        self.generate()
        self.assertEqual(self.rows(2,q="lyon")["total"],2)
        self.assertEqual(self.rows(2,q="M01")["total"],2)
        self.assertEqual(self.rows(2,q="lyon",category="M02")["total"],0)
        self.assertEqual(self.explore(q="Lyon")["overall"],400)
        self.assertEqual([r["values"][1] for r in self.rows(2,sort=1)["rows"]],["M03","M01","M01","M02"])

    def test_analysis(self):
        self.generate()
        a=self.explore()
        self.assertEqual({g["name"]:g["value"] for g in a["groups"]},{"Lyon":400,"Paris":50,"Brest":20})
        self.assertEqual({i["name"]:i["delta"] for i in a["comparison"]["items"]},{"Lyon":200,"Paris":-50,"Brest":20})
        self.assertIn("Lyon"," ".join(a["facts"]))
        self.assertNotIn("M01",str(a))
        self.assertIn("Magasin · Lyon"," ".join(a["facts"]))
        self.assertNotIn("_"," ".join(a["facts"])+a["label"])
        # The names used to compute stay those of the workbook.
        self.assertEqual(a["group"],"Code_Magasin")
        self.assertEqual({g["name"]:g["value"] for g in self.explore(group="ID_Client")["groups"]},
                         {"Marc Roux (C1)":120,"Marc Roux (C2)":50,"Lina Faure":300})

    def test_personal_names_are_masked(self):
        self.generate()
        with patch("backend.app.services.exploration.hosted",return_value=True),\
             patch("backend.app.services.exploration.compose",side_effect=RuntimeError) as compose:
            for group,expected in (("ID_Client",{"Marc Roux (C1)","Marc Roux (C2)","Lina Faure"}),("Code_Magasin",set())):
                with self.assertRaises(RuntimeError):
                    self.explore(group=group,explain=True)
                self.assertEqual(compose.call_args.args[3],expected)

    def test_live_and_export(self):
        self.generate()
        first=self.rows(0)["rows"][0]["id"]
        self.write(index=0,id=first,action="edit",values=["M01","Lyon Centre"])
        self.assertIn("Lyon Centre",[b["name"] for b in self.rows(2)["bars"]])
        book=load_workbook(BytesIO(self.c.get(self.url+"export").content))
        self.assertEqual(book["Ventes"]["B2"].value,"M01")

    def test_codes_without_names(self):
        link=next(e for e in self.generate(preview=True)["links"] if e["key"]=="Code_Magasin")
        self.assertEqual((link["parent"],link["name"]),("Magasins","Magasin"))
        self.plan["modules"][0]["fields"]=["Code_Magasin"]
        self.generate()
        r=self.rows(2)
        self.assertEqual([b["name"] for b in r["bars"]],["M01","M02","M03"])
        self.assertNotIn("Code_Magasin",r["names"])


class Rules(TestCase):
    def test_naming(self):
        self.assertEqual(naming("Magasins",[field("Code_Magasin"),field("Nom_Responsable"),field("Nom_Magasin")],"Code_Magasin"),"Nom_Magasin")
        self.assertIsNone(naming("Magasins",[field("Nom_Responsable"),field("Ville"),field("Magasin","number")],"Code_Magasin"))
        self.assertEqual(naming("Produits",[field("Ref_Produit"),field("Libelle_Produit")],"Ref_Produit"),"Libelle_Produit")
        self.assertEqual(naming("Fournisseurs",[field("Nom"),field("Raison_Sociale")],"Code"),"Raison_Sociale")

    def test_labels(self):
        self.assertEqual(labels([("A","Nord"),("B","Nord"),("C","A"),("D",None),("E","(vide)"),(None,"Sud")],False),
                         {"A":"Nord (A)","B":"Nord (B)","C":"A (C)","E":"(vide) (E)"})
        self.assertEqual(labels([("A","Li")],True),{"A":"Li (A)"})
        self.assertEqual(labels([(12,"Nord")],False),{"12":"Nord"})
