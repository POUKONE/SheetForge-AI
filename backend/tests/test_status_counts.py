import json
from io import BytesIO
from unittest import TestCase

from fastapi.testclient import TestClient
from openpyxl import Workbook
from backend.app.main import app


class StatusTests(TestCase):
    def setUp(self):
        self.book = Workbook()
        self.book.active.title = "Tableau_de_Bord"
        self.book.active.append(["Vue"])
        self.book.active.append(["Synthèse"])
        self.sheet = self.book.create_sheet("Etudiants")
        self.sheet.append(["ID_Etudiant", "Filiere", "Moyenne", "Statut_Academique"])
        for i in range(2, 5):
            self.sheet.append([f"E{i}", "A" if i < 4 else "B",
                f"=IFERROR(AVERAGEIF(Notes!$A$2:$A$4, A{i}, Notes!$B$2:$B$4), 0)",
                f'=IF(C{i}>=10, "Admis", "Ajourné")'])
        notes = self.book.create_sheet("Notes")
        for row in [["ID_Etudiant", "Note"], ["E2", 8], ["E2", 12], ["E3", 9]]:
            notes.append(row)
        self.file = BytesIO()

    def ask(self, message="Donne-moi le nombre d’étudiant ajourné", prev=None):
        data = dict(worksheet="Tableau_de_Bord", message=message)
        if prev:
            data.update(context_id=prev["context_id"], previous_plan=json.dumps(prev["plan"]))
        else:
            self.book.save(self.file)
        with TestClient(app) as c:
            return c.post("/api/agent/query", files={"file": ("test.xlsx", self.file.getvalue())}, data=data)

    def test_status(self):
        a = self.ask().json()
        self.assertEqual((a["matched"], a["fallback_count"], a["usage"]["api_calls"]), (2, 1, 0))
        self.assertEqual(self.ask("Et les admis ?", a).json()["matched"], 1)
        self.assertEqual([x["result"] for x in self.ask("Et par filière ?", a).json()["rows"]], [1, 1])

    def test_duplicates(self):
        self.sheet["A4"] = "E2"
        self.assertIn("identifiant", self.ask().json()["detail"])

    def test_unknown_filter(self):
        self.assertIn("ambigu", self.ask("Combien d'étudiants ajournés en 2025 ?").json()["detail"])

    def test_static(self):
        for i in range(2, 5):
            self.sheet[f"D{i}"] = "Ajourné" if i == 2 else "Admis"
        self.assertEqual(self.ask("Combien d'étudiants sont ajournés ?").json()["matched"], 1)

    def test_unknown_formula(self):
        self.sheet["C3"] = "=SUM(A2:A3)"
        self.assertIn("recalculer", self.ask().json()["detail"])
