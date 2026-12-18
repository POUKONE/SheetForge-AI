import json
from unittest import TestCase
from backend.tests import test_conversation64 as base
from backend.tests.test_workbook_brain import make_book


class Context65(TestCase):
    setUp = base.Conversation64.setUp
    query = base.Conversation64.query

    def explain(self, first, a, b):
        self.query(first,a)
        prev = self.query("Compare avec février 2026",b)
        data = dict(message="Pourquoi cette baisse ?",interactive=True,conversation=True,header_row=1,
                    mode="auto",discovery_mode="local",context_id=prev["context_id"],
                    baseline_filter=json.dumps(prev["baseline_filter"]),previous_plan=json.dumps(prev["plan"]))
        r = self.c.post("/api/agent/query",data=data,files={"file":("test.xlsx",self.book)})
        self.assertEqual(r.status_code,200)
        result = r.json()
        self.assertEqual(result["usage"]["api_calls"],0)
        self.assertFalse(result["applied"])
        self.assertEqual(result["rows"][0]["result"],b)
        return "\n".join(result["commentary"])

    def test_energy(self):
        message=self.explain("Somme de Energie pour le Sud en janvier 2026",30,10)
        for part in ["Nord passe de 50 à 20","-6,67 points","Nord, -30 (60 %","Temperature passe de 21 à 19","une seule ligne"]:
            self.assertIn(part,message)

    def test_education(self):
        self.book=make_book({"Dossiers":[["Filiere","Note","Date"],["Data",13,"2026-01"],["Data",7,"2026-02"],
                                        ["Droit",16,"2026-01"],["Droit",12,"2026-02"]]})
        message=self.explain("Moyenne de Note pour Data en janvier",13,7)
        self.assertIn("Droit passe de 16 à 12",message)
        self.assertNotIn("contribution",message)

    def test_coverage(self):
        self.book=make_book({"Atelier":[["Equipe","Volume","Date"],["Bleue",12,"2026-01"],["Bleue",3,"2026-02"],
                                       ["Verte",10,"2026-01"],["Bleue",2,"2026-01"]]})
        message=self.explain("Somme de Volume pour Bleue en janvier",14,3)
        self.assertIn("périmètre",message)
        self.assertIn("Moyenne par ligne · 7 puis 3",message)
        self.assertNotIn("contribution",message)

    def test_zero(self):
        self.book=make_book({"Atelier":[["Volume","Date"],[0,"2026-01"],[-1,"2026-02"]]})
        self.assertIn("Taux non calculé",self.explain("Somme de Volume en janvier",0,-1))

    def test_anomaly(self):
        self.book=make_book({"Atelier":[["Volume","Date"]]+[[20+i%3,f"2025-{i:02}"] for i in range(1,13)]
                            +[[20,"2026-01"],[2,"2026-02"],[999,"2026-03"]]})
        message=self.explain("Somme de Volume en janvier 2026",20,2)
        self.assertIn("13 mois antérieurs",message)
        self.assertIn("Valeur atypique",message)
