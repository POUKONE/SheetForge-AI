"""Reproduce the founder demo without credentials, network or permanent app data."""
import json
import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.account_helper import isolate_accounts, sign_in
from demo_v6 import create_demo


class FounderDemo(TestCase):
    def test_approval_to_explanation(self):
        isolate_accounts(self)
        buf = BytesIO()
        create_demo(buf)
        files = {"file": ("demo.xlsx", buf.getvalue())}
        modules = [
            dict(sheet="Sites", title="Sites", fields=["Code_Site", "Region"]),
            dict(sheet="Releves", title="Releves", fields=["Site_ID", "Date", "Energie",
                 "Temperature", "Alerte"], measure="Energie", agg="sum", group="Alerte"),
        ]
        with TemporaryDirectory() as folder, patch.dict(os.environ, {"SHEETFORGE_APPS_DIR": folder}), TestClient(app) as c:
            sign_in(c)

            def generate(approved):
                plan = dict(title="Energy Monitor", approved=approved, modules=modules)
                return c.post("/api/apps/generate", files=files, data={"blueprint": json.dumps(plan)})

            self.assertEqual(generate(False).status_code, 409)
            self.assertFalse(list(Path(folder).iterdir()))
            created = generate(True)
            self.assertEqual(created.status_code, 200, created.text[:180])
            c.headers["X-App-Key"] = created.json()["key"]
            rows = c.get("/api/apps/rows", params={"index": 1}).json()
            self.assertEqual(rows["value"], 110)
            snapshot = c.get("/api/apps/export")
            self.assertEqual(snapshot.status_code, 200)
            state = {}
            for question, expected in [
                ("Quelle est la somme de l’énergie pour le Nord en janvier 2026 ?", 50),
                ("Et pour le Sud ?", 30),
                ("Compare avec février", 10),
                ("Explique ce résultat", 10),
            ]:
                data = dict(message=question, header_row=1, mode="auto", interactive=True,
                            conversation=True, discovery_mode="local", **state)
                res = c.post("/api/agent/query", files={"file": ("export.xlsx", snapshot.content)}, data=data)
                self.assertEqual(res.status_code, 200, res.text[:250])
                answer = res.json()
                self.assertEqual(answer.get("rows", [{}])[0].get("result"), expected, str(answer)[:400])
                state = dict(context_id=answer["context_id"], previous_plan=json.dumps(answer["plan"]))
                if answer.get("baseline_filter"):
                    state["baseline_filter"] = json.dumps(answer["baseline_filter"])
            self.assertIn("Nord, -30 (60 %", str(answer["commentary"]))
            self.assertIn("-66,67", str(answer["commentary"]))
