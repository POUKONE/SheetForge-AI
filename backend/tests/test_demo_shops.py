"""The demo offered on the home page: same file as its generator, and answers without any model."""
from io import BytesIO
import json
from pathlib import Path
import re
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.app.main import app
from backend.tests.account_helper import isolate_accounts, sign_in
from demo_magasins import DEST, create_demo

SRC=Path(__file__).resolve().parents[2]/"frontend"/"src"
PAGE=SRC/"pages"/"ImportPage.tsx"
CHOICES=(SRC/"generated"/"demo.ts").read_text("utf8")


def content(source):
    return {ws.title:list(ws.iter_rows(values_only=True)) for ws in load_workbook(source)}


class Shops(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=content(DEST)

    def ask(self,question):
        with TestClient(app) as c,patch("backend.app.agents.provider.requests.post",side_effect=AssertionError("modèle appelé")):
            r=c.post("/api/agent/query",files={"file":("demo.xlsx",DEST.read_bytes())},
                     data=dict(message=question,interactive="true",conversation="true",discovery_mode="hybrid",mode="auto"))
        self.assertEqual(r.status_code,200,r.text)
        self.assertFalse(r.json().get("usage",{}).get("api_calls"))
        return {x["group"]:x["result"] for x in r.json()["rows"]}

    def sales(self,month=None):
        cities={r[0]:r[2] for r in self.data["Magasins"][1:]}
        totals=dict.fromkeys(cities.values(),0)
        for _,day,shop,_,_,amount in self.data["Ventes"][1:]:
            totals[cities[shop]]+=amount if month in (None,day.month) else 0
        return totals

    def test_file_is_up_to_date(self):
        buffer=BytesIO()
        create_demo(buffer)
        self.assertEqual(content(buffer),self.data)
        self.assertIn(DEST.name,CHOICES)

    def test_app_shows_names_and_days(self):
        isolate_accounts(self)
        with TestClient(app) as c:
            sign_in(c)
            fields=lambda sheet:list(self.data[sheet][0])
            plan=dict(title="Mes magasins",approved=True,modules=[
                dict(sheet="Ventes",title="Ventes",fields=fields("Ventes"),measure="Montant",group="Code_Magasin",agg="sum"),
                dict(sheet="Magasins",title="Magasins",fields=fields("Magasins"))])
            key=c.post("/api/apps/generate",files={"file":(DEST.name,DEST.read_bytes())},data={"blueprint":json.dumps(plan)}).json()["key"]
            r=c.get("/api/apps/rows?index=0",headers={"X-App-Key":key}).json()
        self.assertEqual({x["name"].removeprefix("Boutique "):x["value"] for x in r["bars"]},self.sales())
        # A day, without its midnight.
        self.assertEqual(r["rows"][0]["values"][1],self.data["Ventes"][1][1].date().isoformat())

    def test_choices_exist_in_the_file(self):
        found=re.findall(r'(\w+):\{measure:"(\w*)",group:"(\w*)"',CHOICES)
        self.assertEqual({sheet for sheet,_,_ in found},set(self.data))
        for sheet,*fields in found:
            self.assertLessEqual(set(filter(None,fields)),set(self.data[sheet][0]),sheet)

    def test_story_told_on_the_page(self):
        october,november=self.sales(10),self.sales(11)
        self.assertEqual([c for c in october if november[c]<=october[c]],["Bordeaux"])

    def test_questions_shown_on_the_page(self):
        shown=re.findall('"(.+)"',PAGE.read_text("utf8").split("const QUESTIONS = [")[1].split("];")[0])
        low=sum(r[1]=="M03" and r[3]<10 for r in self.data["Stocks"][1:])
        expected=[self.sales(),{None:self.sales(11)["Bordeaux"]},{None:low}]
        self.assertEqual([self.ask(q) for q in shown],expected)
