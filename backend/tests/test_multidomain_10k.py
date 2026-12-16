"""Run from the repository root with unittest or pytest, no live model needed."""
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend.app.main import app
from backend.app.schemas.agent import AgentDecision, TokenUsage


def make_file(count=10_000, extra=0):
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Énergie")
    sheet.append(["Compteur", None, "kWh", "Statut", "Statut"])
    for i in range(count):
        sheet.append([f"{i:05d}", "Zone A", i % 1000,
                      f'=IF(C{i+2}>500,"Alerte","Normal")', "Vérifié"])
    if extra:
        other = book.create_sheet("Autre")
        other.append(["Identifiant"])
        for i in range(extra):
            other.append([i])
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def sample(*rows):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


class TestMultidomain(TestCase):
    def post(self, content, path="workbooks/analyze", **data):
        with TestClient(app) as client:
            return client.post("/api/" + path, files={"file": ("sample.xlsx", content)}, data=data)

    def test_six_domains(self):
        cases = [
            ("Stock", "<", 10, 15, [9, 10, 14, 15], 2),
            ("Consommation", ">", 500, 450, [450, 480, 500, 520], 2),
            ("Note", ">=", 10, 12.5, [9, 10, 12, 13], 2),
            ("Solde", "<=", 0, -100, [-150, -100, -50, 0], 2),
            ("Taille du foyer", "=", 2, 3, [1, 2, 2, 3], 3),
            ("Places libres", "<>", 0, 1, [0, 1, 1, 2], 3),
        ]
        for label, op, old, new, values, expected in cases:
            with self.subTest(label=label):
                rows = [[x, f'=IF(A{i}{op}{old},"Oui","Non")'] for i, x in enumerate(values, 2)]
                data = sample([label, "Résultat"], *rows)
                self.assertEqual(self.post(data).json()["summary"]["supported_formulas"], 4)
                result = self.post(data, "workbooks/simulate", rule_source="Sheet!B2", proposed_threshold=new)
                self.assertEqual(result.json()["summary"]["affected_rows"], expected)

    def test_exact_limit(self):
        data = make_file()
        result = self.post(data)
        self.assertEqual(result.status_code, 200)
        body = result.json()
        self.assertEqual(body["summary"]["total_rows"], 10_000)
        self.assertEqual(body["summary"]["supported_formulas"], 10_000)
        edits = body["data_profile"]["import_report"]["Énergie"]["header_edits"]
        self.assertEqual([x["assigned"] for x in edits], ["Colonne_B", "Statut_2"])
        sim = self.post(data, "workbooks/simulate", rule_source="Énergie!D2", proposed_threshold=450)
        self.assertEqual(sim.json()["summary"]["affected_rows"], 500)

    def test_total_across_sheets(self):
        data = make_file(6000, 4000)
        self.assertEqual(self.post(data).json()["summary"]["total_rows"], 10_000)
        self.assertEqual(self.post(make_file(6000, 4001)).status_code, 422)

    def test_blank_lines_keep_addresses(self):
        data = sample([], ["Note", None], [], [11, '=IF(A4>=10,"Oui","Non")'])
        body = self.post(data, "workbooks/simulate", rule_source="Sheet!B4", proposed_threshold=12).json()
        self.assertEqual(body["changes"][0]["source_cell"], "Sheet!A4")

    def test_no_header(self):
        data = sample(["001", 7], ["002", 9])
        self.assertEqual(self.post(data, header_row=0).json()["summary"]["total_rows"], 2)

    def test_title(self):
        data = sample(["Rapport"], ["Code", "Note"], ["A", 9])
        self.assertEqual(self.post(data, header_row=2).json()["summary"]["total_rows"], 1)

    def test_no_formula(self):
        data = sample(["Ville", "Habitants"], ["A", 45])
        result = self.post(data, "agent/workbook", message="Analyse le fichier").json()
        self.assertEqual(result["action"], "profile")
        self.assertEqual(result["usage"]["api_calls"], 0)

    def test_choice(self):
        data = sample(["a", "b", "c"], [3, '=IF(A2>1,"Y","N")', '=IF(A2<9,"Y","N")'])
        result = self.post(data, "agent/workbook", message="Explique").json()
        self.assertEqual(len(result["choices"]), 2)
        self.assertFalse(result["applied"])

    @patch("backend.app.agents.business_agent.ask_ollama")
    def test_french_decimal(self, ask):
        ask.return_value = AgentDecision(action="change_threshold", proposed_threshold=12.5), TokenUsage()
        data = sample(["Note", "Décision"], [11, '=IF(A2>=10,"Admis","Non")'])
        result = self.post(data, "agent/workbook", message="Passe le seuil à 12,5.").json()
        self.assertIn("Note", result["message"])
        self.assertEqual(result["simulation"]["summary"]["delta"], -1)
        self.assertTrue(result["requires_human_review"])
        self.assertFalse(result["applied"])

    @patch("backend.app.agents.business_agent.ask_ollama")
    def test_negative(self, ask):
        ask.return_value = AgentDecision(action="change_threshold", proposed_threshold=-18), TokenUsage()
        data = sample(["Température", "Statut"], [-17, '=IF(A2<-15,"Oui","Non")'])
        result = self.post(data, "agent/workbook", message="Fixe le seuil à -18 °C.").json()
        self.assertEqual(result["simulation"]["summary"]["delta"], -1)

    @patch("backend.app.agents.business_agent.ask_ollama")
    def test_punctuation_and_wrong_number(self, ask):
        ask.return_value = AgentDecision(action="change_threshold", proposed_threshold=15), TokenUsage()
        data = sample(["Places", "Statut"], [11, '=IF(A2>=10,"Oui","Non")'])
        for text, action in [("Passe le seuil à 15.", "change_threshold"),
                             ("Passe le seuil à 18.", "clarify"),
                             ("Augmente le seuil de 15.", "clarify")]:
            result = self.post(data, "agent/workbook", message=text).json()
            self.assertEqual(result["action"], action)


if __name__ == "__main__":
    from pathlib import Path
    with Path("Energie_10000.xlsx").open("xb") as output:
        output.write(make_file())
