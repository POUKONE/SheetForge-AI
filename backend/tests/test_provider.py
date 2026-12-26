import json
import os
from unittest import TestCase
from unittest.mock import Mock,patch
from concurrent.futures import ThreadPoolExecutor
import requests
from fastapi.testclient import TestClient
from backend.app.agents import provider
from backend.app.main import app
from backend.app.services import business,discovery,owners
from backend.tests import test_apps,test_dashboard62
from backend.tests.account_helper import isolate_accounts,sign_in
from backend.tests.test_measures import DEMO,step

QUESTION="Donne-moi la température moyenne de tous les relevés"
KEY="cle-de-test-secrete"


def gemini(content,finish="STOP"):
    data=dict(candidates=[dict(content=dict(parts=[dict(text="réflexion",thought=True),dict(text=json.dumps(content))]),finishReason=finish)],
              usageMetadata=dict(promptTokenCount=100,candidatesTokenCount=20,thoughtsTokenCount=5))
    return Mock(status_code=200,text="",json=lambda:data)


def refused(code,text="{}"):
    return Mock(status_code=code,text=text)


PLAN=gemini({"steps":[step("avg","Temperature")]})


READING=dict(title="Suivi énergétique des sites",sector="Énergie",
    description="L’entreprise suit la consommation et la température de ses sites. Elle compte 12 sites.",
    sheets=[dict(sheet="Releves",title="Relevés mensuels",role="Suit les mesures.",row="Un relevé par site et par mois.",useful=True,
                 measure="Temperature",aggregate="mean",group="Site_ID"),
            dict(sheet="Sites",title="Sites",role="Décrit les sites.",row="Un site.",useful=True,measure="Code_Site",aggregate="sum",group="Inconnue"),
            dict(sheet="Fantome",title="X",role="",row="",useful=True,measure="",aggregate="count",group="")],
    columns=[dict(sheet="Releves",column="Energie",meaning="Énergie consommée.",unit="GWh",synonyms=["conso","température","prix"]),
             dict(sheet="Releves",column="Temperature",meaning="Température relevée.",unit="",synonyms=[])],
    questions=["Quelle est l’énergie totale par site ?"],watch=["Les hausses de température."])


def brain(plan=None,text="Tes sites affichent une température moyenne de 18,25.",reading=READING,questions=()):
    """A simulated Gemini: reading of the workbook, plan or written answer, according to the schema."""
    def answer(url,json,**_):
        fields=json["generationConfig"]["responseJsonSchema"]["properties"]
        if "description" in fields:
            return gemini(reading)
        if "text" in fields:
            return gemini(dict(text=text,questions=list(questions)))
        return plan or PLAN
    return answer


def sent(post,field):
    return [c.kwargs["json"] for c in post.call_args_list if field in c.kwargs["json"]["generationConfig"]["responseJsonSchema"]["properties"]]


class Provider(TestCase):
    def setUp(self):
        isolate_accounts(self)
        business.forget()
        discovery._cache.clear()
        self.env(SHEETFORGE_AI="gemini",GEMINI_API_KEY=KEY,GEMINI_MODEL="",SHEETFORGE_AI_DAILY_LIMIT="30",SHEETFORGE_AI_TOTAL_LIMIT="")
        self.client=TestClient(app)
        sign_in(self.client)
        self.raw=DEMO.read_bytes()

    def env(self,**values):
        change=patch.dict(os.environ,values)
        change.start()
        self.addCleanup(change.stop)

    def ask(self,question=QUESTION,client=None,**data):
        return (client or self.client).post("/api/agent/query",files={"file":("demo.xlsx",self.raw)},
            data={"message":question,"mode":"auto","interactive":"true","conversation":"true",
                  "discovery_mode":"hybrid","header_row":1,**data})

    def left(self):
        return self.client.get("/api/agent/ai").json()

    def test_gemini_answers(self):
        with patch("requests.post",side_effect=brain()) as post:
            a=self.ask().json()
        self.assertEqual(a["rows"][0]["result"],18.25)
        self.assertEqual((a["usage"]["model"],a["usage"]["api_calls"],a["usage"]["total_tokens"]),("gemini-3.5-flash-lite",3,375))
        self.assertEqual(a["text"],"Tes sites affichent une température moyenne de 18,25.")
        url,call=post.call_args.args[0],post.call_args.kwargs
        self.assertTrue(url.startswith("https://generativelanguage.googleapis.com/"))
        self.assertEqual(call["headers"],{"x-goog-api-key":KEY})
        self.assertFalse(call["allow_redirects"])
        # Neither the key nor the account goes in the address or in the body.
        self.assertNotIn(KEY,url+json.dumps(call["json"]))
        self.assertNotIn("fondateur",json.dumps(call["json"]))
        self.assertEqual(self.left(),dict(name="Gemini",model="gemini-3.5-flash-lite",hosted=True,limit=30,used=3,full=False))

    def test_absent_measure_and_month(self):
        with patch("requests.post",side_effect=brain()):
            self.assertIn("« pression »",self.ask("Quelle est la pression moyenne des relevés ?").json()["overview"][0])
            self.assertEqual(self.ask("Donne-moi la température moyenne relevée en janvier").json()["rows"][0]["result"],19.5)

    def test_qwen_is_the_default(self):
        reply=Mock(status_code=200,json=lambda:{"message":{"content":json.dumps({"steps":[step("avg","Temperature")]})},
                                                "prompt_eval_count":1,"eval_count":1})
        for value in ("","qwen"):
            with self.subTest(value=value),patch.dict(os.environ,{"SHEETFORGE_AI":value}),patch("requests.post",return_value=reply) as post:
                for _ in range(4):
                    self.assertEqual(self.ask().json()["rows"][0]["result"],18.25)
                self.assertIn("/api/chat",post.call_args.args[0])
                self.assertNotIn("googleapis",post.call_args.args[0])
                self.assertEqual((self.left()["name"],self.left()["limit"]),("Qwen",None))
        self.assertEqual(self.left()["used"],0)

    def test_total_limit(self):
        with ThreadPoolExecutor(8) as pool:
            taken=list(pool.map(lambda i:owners.take_call(f"compte{i%4}",5,7),range(40)))
        self.assertEqual(len([x for x in taken if x]),7)
        self.assertEqual(owners.all_calls_today(),7)
        # A refused call frees a place for any account, including a new one.
        owners.give_back("compte"+str(next(i%4 for i,x in enumerate(taken) if x)),owners.today())
        self.assertTrue(owners.take_call("nouveau",5,7))
        self.assertIsNone(owners.take_call("encore",5,7))
        with patch.dict(os.environ,{"SHEETFORGE_AI_TOTAL_LIMIT":"7"}),patch("requests.post") as post:
            answer=self.ask("Pourquoi la température varie-t-elle autant ?")
            self.assertIn("ensemble des utilisateurs",answer.text)
            self.assertTrue(self.left()["full"])
            self.assertEqual(self.left()["used"],0)
            post.assert_not_called()
        # The count starts again the next day.
        with patch("backend.app.services.owners.today",return_value="2999-01-01"):
            self.assertTrue(owners.take_call("encore",5,7))
        for value,limit in (("",200),("abc",200),("0",0),("-3",0),("12",12)):
            with patch.dict(os.environ,{"SHEETFORGE_AI_TOTAL_LIMIT":value}):
                self.assertEqual(provider.total_limit(),limit)

    def test_quota(self):
        with patch.dict(os.environ,{"SHEETFORGE_AI_DAILY_LIMIT":"3"}),patch("requests.post",side_effect=brain()) as post:
            # Reading, plan, written answer.
            self.assertTrue(self.ask().json()["text"])
            a=self.ask().json()
            self.assertIn("tes 3 appels IA du jour",a["overview"][0])
            self.assertEqual(a["usage"]["api_calls"],0)
            self.assertEqual(self.ask(interactive="false").status_code,503)
            self.assertEqual(post.call_count,3)
            # Direct calculations need no call.
            self.assertEqual(self.ask("Somme de Energie en janvier").json()["rows"][0]["result"],80)
            # Another account has its own quota.
            other=TestClient(app)
            sign_in(other,"autre@exemple.fr")
            self.assertTrue(self.ask(client=other).json()["rows"])
            # The quota starts again the next day.
            with patch.object(owners,"today",return_value="2999-01-01"):
                self.assertTrue(self.ask().json()["rows"])

    def test_simultaneous_calls(self):
        with ThreadPoolExecutor(8) as pool:
            taken=list(pool.map(lambda _:owners.take_call("compte",5,100),range(20)))
        self.assertEqual(sum(bool(x) for x in taken),5)
        self.assertEqual(owners.calls_today("compte"),5)

    def test_refused_call_is_not_counted(self):
        for code,text,word in [(401,"{}","indisponible"),(429,'"retryDelay": "40s"',"trop de demandes"),(500,"{}","indisponible")]:
            with self.subTest(code=code),patch("requests.post",return_value=refused(code,text+KEY)),patch.object(provider,"sleep"):
                a=self.ask().json()
                self.assertIn(word,a["overview"][0])
                self.assertNotIn(KEY,json.dumps(a))
                self.assertEqual(self.left()["used"],0)

    def test_short_outage_is_retried(self):
        with patch("requests.post",side_effect=[refused(503),gemini(READING),PLAN,gemini(dict(text="La moyenne est de 18,25.",questions=[]))]) as post,patch.object(provider,"sleep"):
            self.assertTrue(self.ask().json()["text"])
        self.assertEqual((post.call_count,self.left()["used"]),(4,3))

    def test_timeout(self):
        with patch("requests.post",side_effect=requests.ReadTimeout):
            self.assertIn("Gemini ne répond pas",self.ask().json()["overview"][0])

    def test_settings(self):
        for values,word in [({"GEMINI_API_KEY":""},"GEMINI_API_KEY"),({"SHEETFORGE_AI":"gemni"},"SHEETFORGE_AI"),
                            ({"GEMINI_MODEL":"../autre"},"GEMINI_MODEL")]:
            with self.subTest(values=values),patch.dict(os.environ,values),patch("requests.post") as post:
                # The detail is for the server log, not for the user.
                with self.assertLogs("uvicorn.error","WARNING") as log:
                    answer=self.ask()
                self.assertIn(word," ".join(log.output))
                self.assertIn("indisponible pour le moment",answer.json()["overview"][0])
                self.assertNotIn(word,answer.text)
                post.assert_not_called()

    def test_no_account_no_call(self):
        with patch("requests.post") as post,self.assertRaises(provider.AIRefusal):
            provider.ask_gemini({},10)
        post.assert_not_called()
        self.assertEqual(TestClient(app).get("/api/agent/ai").status_code,401)

    def test_other_callers(self):
        with patch("requests.post",side_effect=brain()):
            r=self.client.post("/api/agent/discover",files={"file":("demo.xlsx",self.raw)},data={"header_row":1}).json()
        self.assertEqual((r["usage"]["model"],r["warning"]),("gemini-3.5-flash-lite",None))
        self.assertEqual(r["business"]["read"],{"Sites":[2,2],"Releves":[4,4]})
        with patch("requests.post",return_value=gemini(dict(action="explain_rule",proposed_threshold=None))):
            r=self.client.post("/api/agent/chat",json=dict(message="Explique la règle",current_threshold=10,rule_source="Releves!E2"))
        self.assertEqual((r.status_code,r.json()["model"]),(200,"gemini-3.5-flash-lite"))
        with patch("requests.post",return_value=gemini(dict(operation="avg",column="Temperature"))):
            r=self.client.post("/api/agent/query",files={"file":("demo.xlsx",self.raw)},
                               data={"message":"Quelle est la température moyenne en janvier ?","worksheet":"Releves","header_row":1})
        self.assertEqual(r.json()["rows"][0]["result"],19.5)
        self.assertEqual(self.left()["used"],3)
        # The quota also covers the written answers, which fall back to the verified text.
        with patch.dict(os.environ,{"SHEETFORGE_AI_DAILY_LIMIT":"3"}):
            first=self.ask("Somme de Energie en janvier").json()
            a=self.ask("Explique ce résultat",previous_plan=json.dumps(first["plan"]),context_id=first["context_id"]).json()
        self.assertIn("appels IA du jour",a["ai_notice"])
        self.assertTrue(a["commentary"])


class Analytics(TestCase):
    """The page of a created app uses the same quota."""
    setUp=test_apps.Apps.setUp
    generate=test_apps.Apps.generate
    energy=test_dashboard62.Dashboard.energy

    def test_priority(self):
        self.energy()
        body=dict(index=1,version=1,measure="Energie",group="Site_ID",other="Temperature",date="Date",agg="sum",explain=True)
        settings=dict(SHEETFORGE_AI="gemini",GEMINI_API_KEY=KEY,GEMINI_MODEL="",SHEETFORGE_AI_DAILY_LIMIT="2")
        with patch.dict(os.environ,settings),patch("requests.post",side_effect=brain(text="Tout va bien, la moyenne est de 999.")) as post:
            # An invented figure is refused, then the quota is used.
            self.assertIsNone(self.c.post(self.url+"explore",json=body).json()["text"])
            self.assertIn("appels IA du jour",self.c.post(self.url+"explore",json=body).json()["notice"])
            self.assertEqual(post.call_count,2)
        with patch.dict(os.environ,{**settings,"SHEETFORGE_AI_DAILY_LIMIT":"9"}),patch("requests.post",side_effect=brain(text="L’énergie passe de 80 à 30, soit un écart de 50.")):
            self.assertIn("80 à 30",self.c.post(self.url+"explore",json=body).json()["text"])
