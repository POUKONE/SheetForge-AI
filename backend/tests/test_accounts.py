import time
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import jwt
from backend.app.main import app
from backend.app.services import owners
from backend.tests import test_apps
from backend.tests.account_helper import make_token, sign_in


class Accounts(test_apps.TestCase):
    setUp=test_apps.Apps.setUp
    generate=test_apps.Apps.generate
    rows=test_apps.Apps.rows

    def client(self,email=None):
        c=TestClient(app)
        self.addCleanup(c.close)
        if email:
            sign_in(c,email)
        return c

    def status(self,token):
        return self.client().get(self.url+"mine",headers={"Authorization":"Bearer "+token}).status_code

    def test_tokens(self):
        self.assertEqual(self.status(make_token()),200)
        bad={
            "expired":make_token(exp=int(time.time())-60),
            "no expiry":make_token(exp=None),
            "no user":make_token(sub=None),
            "other project":make_token(iss="https://autre.supabase.co/auth/v1"),
            "other audience":make_token(aud="anon"),
            "forged":make_token(key=ec.generate_private_key(ec.SECP256R1())),
            "shared secret":make_token(key="s"*40,algorithm="HS256"),
            "unsigned":make_token(key=None,algorithm="none"),
            "garbage":"pas-un-jeton",
        }
        for name,token in bad.items():
            with self.subTest(name):
                self.assertEqual(self.status(token),401)

    def test_accounts_unavailable(self):
        with patch("backend.app.api.auth.signing_key",side_effect=jwt.PyJWKClientConnectionError("hors ligne")):
            self.assertEqual(self.status(make_token()),503)
        with patch.dict("os.environ",{"SUPABASE_URL":""}):
            self.assertEqual(self.status(make_token()),503)

    def test_creation_needs_account(self):
        del self.c.headers["Authorization"]
        self.generate(401,preview=True)
        self.generate(401)
        self.assertFalse(list(self.root.iterdir()))

    def test_link_alone_is_not_enough(self):
        self.generate()
        other=self.client("autre@exemple.fr")
        other.headers["X-App-Key"]=self.c.headers["X-App-Key"]
        change=dict(index=1,version=1,action="delete",id=1,confirmed=True)
        for r in (other.get(self.url+"current"),other.get(self.url+"rows?index=1"),other.get(self.url+"export"),
                  other.post(self.url+"records",json=change),other.post(self.url+"explore",json=dict(index=1,version=1)),
                  other.post(self.url+"claim"),other.delete(self.url+"current?confirmed=true")):
            self.assertEqual(r.status_code,404,r.request.url)
        self.assertEqual(self.rows()["total"],2)

    def test_list_only_own_apps(self):
        self.generate()
        listed=self.c.get(self.url+"mine").json()
        self.assertEqual([(a["key"],a["title"]) for a in listed],[(self.c.headers["X-App-Key"],"Observatoire")])
        self.assertEqual(self.client("autre@exemple.fr").get(self.url+"mine").json(),[])
        self.c.delete(self.url+"current?confirmed=true")
        self.assertEqual(self.c.get(self.url+"mine").json(),[])

    def test_claim_older_app_once(self):
        self.generate()
        owners.detach_app(self.c.headers["X-App-Key"])
        self.assertEqual(self.c.get(self.url+"current").status_code,409)
        self.assertEqual(self.c.post(self.url+"claim").status_code,200)
        self.assertEqual(self.rows()["total"],2)
        other=self.client("autre@exemple.fr")
        other.headers["X-App-Key"]=self.c.headers["X-App-Key"]
        self.assertEqual(other.post(self.url+"claim").status_code,404)

    def test_every_private_route_needs_account(self):
        c=self.client()
        c.headers["X-App-Key"]="a"*64
        checked=set()
        for path,methods in c.get("/openapi.json").json()["paths"].items():
            if path in ("/","/health"):
                continue
            for method,spec in methods.items():
                content=spec.get("requestBody",{}).get("content",{})
                # Valid enough to reach the account check, whatever the route expects.
                form={"files":{"file":("a.xlsx",self.book)}} if "multipart/form-data" in content else {}
                with self.subTest(path=path,method=method):
                    response=c.request(method,path,**form)
                    self.assertEqual(response.status_code,401,response.text[:200])
                checked.add(path)
        self.assertLessEqual({"/api/workbooks/analyze","/api/workbooks/prepare","/api/agent/chat","/api/agent/workbook",
                              "/api/agent/discover","/api/agent/query","/api/apps/generate"},checked)

    def test_assistant_opens_with_account(self):
        r=self.c.post("/api/agent/query",files={"file":("a.xlsx",self.book)},data={"message":"Somme de Energie","worksheet":"Mesures"})
        self.assertEqual((r.status_code,r.json()["rows"][0]["result"]),(200,40))
