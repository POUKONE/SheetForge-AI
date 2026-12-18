from unittest.mock import patch, Mock
import requests
from backend.tests import test_conversation64 as base
import json


class Explanation(base.TestCase):
    setUp=base.Conversation64.setUp
    query=base.Conversation64.query

    def prepare(self):
        self.query("Somme de Energie pour le Sud en janvier 2026",30)
        b=self.query("Compare avec février",10)
        self.assertEqual(b["baseline_filter"]["value"],"2026-01")
        return b

    def explain(self,b):
        data=dict(message="Explique ce résultat",interactive=True,conversation=True,header_row=1,
                  mode="auto",discovery_mode="hybrid",context_id=b["context_id"],
                  baseline_filter=json.dumps(b["baseline_filter"]),previous_plan=json.dumps(b["plan"]))
        r=self.c.post("/api/agent/query",data=data,files={"file":("test.xlsx",self.book)})
        self.assertEqual(r.status_code,200)
        return r.json()

    @patch.dict("os.environ",{"SHEETFORGE_EXPLAIN_TIMEOUT":"12"})
    def test_timeout(self):
        b=self.prepare()
        with patch("backend.app.agents.context_model.requests.post",side_effect=requests.ReadTimeout) as post:
            out=self.explain(b)
            self.assertEqual(post.call_args.kwargs["timeout"],(3,12))
            self.assertEqual(out["qwen_diagnostic"]["status"],"timeout")
            self.assertEqual(out["reading_origin"],"Explication locale")
            self.assertIn("-66,67",str(out["commentary"]))
            self.assertIn("10 − 30",str(out["commentary"]))
            self.assertIn("2026-01",str(out["commentary"]))
            self.assertEqual(out["usage"]["api_calls"],1)

    def test_model_and_fallbacks(self):
        b=self.prepare()
        for code,content,status in [(200,'{"lead":0,"question":1}',"ok"),(404,"","http_error"),
                                    (500,"","http_error"),(200,"invalid","invalid_response"),
                                    (200,'{"lead":999,"question":1}',"invalid_index")]:
            reply=Mock(status_code=code)
            reply.json.return_value=dict(message=dict(content=content),eval_count=5,prompt_eval_count=10,load_duration=45000000)
            with patch("backend.app.agents.context_model.requests.post",return_value=reply):
                out=self.explain(b)
                self.assertEqual(out["qwen_diagnostic"]["status"],status)
                self.assertTrue(any("-66,67" in x for x in out["commentary"]))
                if status=="ok":
                    self.assertEqual(out["usage"]["total_tokens"],15)
                    self.assertEqual(out["qwen_diagnostic"]["load_duration_ms"],45)
                    self.assertIn("Qwen",out["reading_origin"])

    def test_wrong_filter(self):
        b=self.prepare()
        b["baseline_filter"]["column"]="absent"
        self.assertEqual(self.explain(b)["kind"],"clarify")
