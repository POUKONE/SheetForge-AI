import json
from unittest import TestCase
from unittest.mock import patch
import pandas as pd
from backend.app.agents import qwen_analysis
from backend.app.services import business,discovery
from backend.app.services.query_engine import Plan
from backend.app.services.records import personal
from backend.app.services.writer import facts_of,unsupported
from backend.tests import test_apps,test_provider
from backend.tests.test_provider import brain,gemini,sent,step


class Reading(TestCase):
    setUp=test_provider.Provider.setUp
    env=test_provider.Provider.env
    ask=test_provider.Provider.ask

    def discover(self,raw=None):
        return self.client.post("/api/agent/discover",files={"file":("a.xlsx",raw or self.raw)},data={"header_row":1}).json()

    def test_every_row_is_sent_once(self):
        with patch("requests.post",side_effect=brain()) as post:
            b=self.discover()["business"]
            self.discover()
            self.ask()
        calls=sent(post,"description")
        self.assertEqual(len(calls),1)
        text=calls[0]["contents"][0]["parts"][0]["text"]
        for value in ("A01|2026-01|50|18","B02","4 lignes, 4 fournies","Alerte dépend de Energie > 30"):
            self.assertIn(value,text)
        # Only what the workbook confirms is kept.
        self.assertEqual(b["description"],"L’entreprise suit la consommation et la température de ses sites.")
        self.assertEqual(set(b["sheets"]),{"Sites","Releves"})
        self.assertEqual((b["sheets"]["Sites"]["measure"],b["sheets"]["Sites"]["group"]),("",""))
        energy=b["columns"]["Releves"]["Energie"]
        self.assertEqual((energy["unit"],energy["synonyms"]),("",["conso"]))

    def test_planner_knows_the_business(self):
        with patch("requests.post",side_effect=brain(gemini({"steps":[step("avg","Energie")]}),"Tu consommes en moyenne 27,5 par relevé.")) as post:
            a=self.ask("Donne-moi la conso moyenne de tous les relevés").json()
        self.assertEqual((a["rows"][0]["result"],a["text"]),(27.5,"Tu consommes en moyenne 27,5 par relevé."))
        self.assertIn("Énergie consommée",sent(post,"steps")[0]["contents"][0]["parts"][0]["text"])

    def test_invented_figure_is_not_shown(self):
        with patch("requests.post",side_effect=brain(text="La température moyenne est de 21,4.")):
            a=self.ask().json()
        self.assertNotIn("text",a)
        self.assertEqual(a["rows"][0]["result"],18.25)

    def test_one_rewrite(self):
        texts=iter(["La température moyenne est de 21,4.","La température moyenne est de 18,25."])
        with patch("requests.post",side_effect=lambda url,json,**k:brain(text=next(texts) if "text" in
                json["generationConfig"]["responseJsonSchema"]["properties"] else "")(url,json,**k)) as post:
            self.assertEqual(self.ask().json()["text"],"La température moyenne est de 18,25.")
        self.assertIn("nombre absent",sent(post,"text")[1]["contents"][0]["parts"][0]["text"])

    def test_personal_values_stay_here(self):
        book=test_apps.make_book({"Ventes":[["Client","Email","Montant"],["Alice Martin","alice@exemple.fr",70],["Bruno Petit","b@exemple.fr",30]]})
        plan=gemini({"steps":[dict(step("sum","Montant"),source_sheet="Ventes",group_by="Client")]})
        reading=dict(title="Ventes",sector="Commerce",description="Le commerce suit ses ventes.",columns=[],questions=[],watch=[],
                     sheets=[dict(sheet="Ventes",title="Ventes",role="",row="",useful=True,measure="Montant",aggregate="sum",group="")])
        with patch("requests.post",side_effect=brain(plan,"Personne_1 arrive en tête.",reading)) as post:
            a=self.client.post("/api/agent/query",files={"file":("v.xlsx",book)},data={"message":"Fais-moi le bilan du Montant par Client","mode":"qwen",
                "interactive":"true","conversation":"true","discovery_mode":"hybrid","header_row":1}).json()
        self.assertIn(a["text"],("Alice Martin arrive en tête.","Bruno Petit arrive en tête."))
        everything=json.dumps([c.kwargs["json"] for c in post.call_args_list],ensure_ascii=False)
        for private in ("Alice","Bruno","@exemple.fr"):
            self.assertNotIn(private,everything)

    def test_talk(self):
        with patch("requests.post",side_effect=brain()) as post:
            a=self.ask("Bonjour !").json()
            self.assertIn("L’entreprise suit la consommation",a["text"])
            self.assertEqual(a["choices"],["Quelle est l’énergie totale par site ?"])
            self.assertEqual(self.ask("Merci").json()["usage"]["api_calls"],0)
            self.assertEqual(post.call_count,1)
            self.assertIn("Énergie consommée.",self.ask("Que signifie Energie ?").json()["overview"][0])

    def test_watch_and_ranking(self):
        with patch("requests.post",side_effect=brain(text="Un relevé dépasse la limite.")):
            a=self.ask("Que dois-je surveiller ?").json()
            self.assertIn("Dans la limite (3 lignes), Au-dessus (1 ligne)",a["overview"][0])
            self.assertIn("Point lié à l’activité · Les hausses de température.",a["overview"])
            self.assertEqual(self.ask("De quoi parle ce classeur ?").json()["usage"]["api_calls"],0)
        first=gemini({"steps":[dict(step("sum","Energie"),group_by="Site_ID",order="desc",limit=1)]})
        with patch("requests.post",side_effect=brain(first,"A01 arrive en tête avec 70, devant B02 à 40.")):
            a=self.ask("Dresse le site qui consomme le plus d'énergie").json()
        self.assertEqual([r["result"] for r in a["rows"]],[70,40])
        self.assertIn("devant B02",a["text"])

    def test_group_from_a_linked_sheet(self):
        # The regions are in Sites, linked by Site_ID = Code_Site.
        wrong,right=[gemini({"steps":[dict(step("sum","Energie"),group_by=g,order="desc")]}) for g in ("Site_ID","Region")]
        plans=iter([wrong,right])
        fallback=brain(text="Le Nord consomme 70 et le Sud 40.")
        def answer(url,json,**k):
            return next(plans) if "steps" in json["generationConfig"]["responseJsonSchema"]["properties"] else fallback(url,json,**k)
        with patch("requests.post",side_effect=answer):
            a=self.ask("Fais le bilan de l'énergie totale par région").json()
        self.assertEqual([(r["group"],r["result"]) for r in a["rows"]],[("Nord",70),("Sud",40)])
        self.assertIn("Le Nord consomme 70",a["text"])
        study=gemini(dict(operation="compare",sheet="Releves",measure="Energie",other="",group="Site_ID",time="",aggregate="sum",
                          where=[dict(key="Region",value="Sud")],threshold=None,operator=">"))
        with patch("requests.post",side_effect=brain(study,text="Le Nord consomme 70 et le Sud 40.")):
            a=self.ask("Compare l'énergie du Nord et du Sud").json()
            self.assertEqual(a["study"]["plan"]["group"],"Region")
            self.assertTrue(any("Nord" in x and "70" in x for x in a["overview"]),a["overview"])
            # Computed directly through the same link.
            b=self.ask("Quelle est la température moyenne par région ?").json()
        self.assertEqual({r["group"]:r["result"] for r in b["rows"]},{"Nord":16.5,"Sud":20})

    def test_failed_reading_does_not_block(self):
        with patch("requests.post",side_effect=brain(reading={"title":"X"})) as post:
            self.assertEqual(self.ask().json()["rows"][0]["result"],18.25)
            self.ask()
        self.assertEqual(len(sent(post,"description")),1)

    def test_proposal(self):
        send=lambda **data:self.client.post("/api/apps/generate",files={"file":("d.xlsx",self.raw)},data={"header_row":1,**data})
        with patch("requests.post",side_effect=brain()):
            p=send().json()
        self.assertEqual(p["title"],"Suivi énergétique des sites")
        m=next(x for x in p["modules"] if x["sheet"]=="Releves")
        self.assertEqual((m["title"],m["measure"],m["agg"],m["group"]),("Relevés mensuels","Temperature","mean","Site_ID"))
        self.assertEqual(next(f["meaning"] for f in m["fields"] if f["name"]=="Energie"),"Énergie consommée.")
        plan=dict(title=p["title"],about=p["about"],approved=True,modules=[dict(sheet="Releves",title=m["title"],fields=["Site_ID","Temperature"],
                  measure="Temperature",group="Site_ID",agg="mean",editable=False)])
        key=send(blueprint=json.dumps(plan)).json()["key"]
        current=self.client.get("/api/apps/current",headers={"X-App-Key":key}).json()
        self.assertEqual(current["about"],p["about"])

    def test_large_workbook(self):
        book=test_apps.make_book({"S":[["Ville","Valeur"]]+[["Ville "+"x"*60,i] for i in range(9000)]})
        with patch("requests.post",side_effect=brain()) as post:
            self.client.post("/api/agent/discover",files={"file":("a.xlsx",book)},data={"header_row":1})
        text=sent(post,"description")[0]["contents"][0]["parts"][0]["text"]
        self.assertLess(len(text),business.CHARS+20000)
        self.assertRegex(text,r"9000 lignes, \d{4} fournies")
        # The summary covers all rows, even those that are not sent.
        self.assertIn("- Valeur : de 0 à 8999, moyenne 4499.5",text)

    def test_most_frequent(self):
        plan=[Plan(source_sheet="Retours",operation="count",group_by="Motif",limit=1)]
        f=pd.DataFrame({"Motif":["Défaut","Défaut","Taille"]})
        f.attrs.update(labels={},links=[])
        self.assertEqual(qwen_analysis.validate_steps({"Retours":f},"Quel est le motif de retour le plus fréquent ?",plan)[0].group_by,"Motif")

    def test_readable_groups(self):
        parent=pd.DataFrame({"Code_Magasin":["M1","M2"],"Magasin":["Lyon","Lille"],"Nom_Client":["Léa","Marc"]})
        f=pd.DataFrame({"Code_Magasin":["M1","M2"],"CA":[1,2]})
        f.attrs.update(labels={},links=[("Magasins","Code_Magasin")],aliases=[])
        plan=Plan(source_sheet="Ventes",operation="sum",column="CA",group_by="Code_Magasin")
        group=lambda q,g:qwen_analysis.readable(q,{"Ventes":f,"Magasins":g},plan).group_by
        with patch.dict("os.environ",{"SHEETFORGE_AI":"gemini"}):
            self.assertEqual(group("Quels magasins vendent le plus ?",parent),"Magasin")
            self.assertEqual(group("CA par code magasin",parent),"Code_Magasin")
            # Two shops with the same name must not be merged.
            self.assertEqual(group("Quels magasins vendent le plus ?",parent.assign(Magasin="Lyon")),"Code_Magasin")
            self.assertEqual(group("Quels magasins vendent le plus ?",parent.drop(columns="Magasin")),"Code_Magasin")

    def test_partial_ranking(self):
        a=dict(plan=dict(operation="count",group_by="Motif",order="desc"),rows=[dict(group=g,result=n,rows=n,missing=0) for g,n in (("A",174),("B",169))],
               label="",worksheet="Retours",matched=650,total=650,groups=4)
        facts=json.dumps(facts_of(a),ensure_ascii=False)
        self.assertNotIn("le_plus_bas",facts)
        self.assertIsNone(unsupported("A arrive en tête avec 174, devant B à 169.",facts,""))
        self.assertIsNone(unsupported("A arrive en tête avec 174. Son poids est plus faible que prévu.",facts,""))
        self.assertEqual(unsupported("A est à 174 et B est le plus bas avec 169.",facts,""),"extrême hors du classement fourni")

    def test_sizes(self):
        self.assertEqual(business.shares({"a":100,"b":1000,"c":0},600),{"c":1,"a":1,"b":.5})
        self.assertEqual(business.shares({"a":100,"b":200},600),{"a":1,"b":1})
        for value,size in (("",business.CHARS),("abc",business.CHARS),("300000",300000),("9999999",business.MOST)):
            with patch.dict("os.environ",{"SHEETFORGE_READING_CHARS":value}):
                self.assertEqual(business.room(),size)

    def test_order_number_link(self):
        sheets={"Commandes":pd.DataFrame({"Num_Commande":["C1","C2","C3"]}),"Retours":pd.DataFrame({"Num_Commande":["C1","C1","C3"]})}
        self.assertEqual([(x["label"],x["status"]) for x in discovery.relations(sheets)],
                         [("Retours.Num_Commande → Commandes.Num_Commande","verified")])


class Checks(TestCase):
    facts='{"calcul": "Somme de Energie par Site_ID", "resultats": [{"groupe": "A01", "valeur": "70", "part": "63,6 %"}, {"groupe": "B02", "valeur": "1 240,5"}], "mois": "2026-01"}'
    rows=[dict(group="A01",result=70),dict(group="B02",result=1240.5)]

    def test_accepted(self):
        for text in ("A01 consomme 70, contre 1 240,5 pour B02.","En janvier 2026, A01 pèse 63,6 % du total.","B02 est à 1240,5.","A01 pèse 63,6 pour cent du total.",
                     "Les deux sites sont suivis. A01 est à 70.","Vérifie les relevés, car certains mois peuvent manquer. A01 est à 70."):
            with self.subTest(text=text):
                self.assertIsNone(unsupported(text,self.facts,"Énergie par site ?",self.rows))

    def test_rejected(self):
        for text in ("A01 consomme 71.","En février, A01 est à 70.","A01 consomme 70 kWh.","A01 est à 70 parce que le site est grand.",
                     "C03 est à 70.","A01 atteint 1 240,5.","B02 consomme le double.","Il y a quatre sites.","A01 est à 70 depuis 2024."):
            with self.subTest(text=text):
                self.assertIsNotNone(unsupported(text,self.facts,"Énergie par site ?",self.rows))
        self.assertEqual(unsupported("L’énergie augmente de 50.","De 2026-01 à 2026-02, l’énergie diminue (variation -50).","Quelle évolution ?"),"sens contraire")

    def test_personal(self):
        for c in ("Nom","NomClient","Prénom","Responsable","Vendeur","Commentaire","Email","Téléphone","Mot de passe"):
            self.assertTrue(personal(c),c)
        for c in ("Nom produit","Site_ID","Montant","Ville","Description produit"):
            self.assertFalse(personal(c),c)
