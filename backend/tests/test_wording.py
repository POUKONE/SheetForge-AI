"""Texts shown to users: informal address, no server vocabulary, readable titles."""
from pathlib import Path
import re
import unittest

from backend.app.services.names import heading

ROOT=Path(__file__).resolve().parents[2]
FILES=[p for folder,kinds in (("backend/app",("*.py",)),("frontend/src",("*.ts","*.tsx"))) for kind in kinds for p in (ROOT/folder).rglob(kind)]


class Wording(unittest.TestCase):
    def search(self,pattern,files):
        return [f"{p.name}: {m[0]}" for p in files for m in re.finditer(pattern,p.read_text("utf8"))]

    def test_informal_address(self):
        # A sentence that starts with « Vérifiez », « Choisissez »…
        self.assertEqual(self.search(r"\b(?!Chez|Assez)[A-ZÉ][a-zàâéèêîôû]+ez\b(?!-)",FILES),[])

    def test_no_server_vocabulary(self):
        screens=[p for p in FILES if p.suffix in (".ts",".tsx")]
        self.assertGreater(len(screens),20)
        self.assertEqual(self.search(r"FastAPI|questions\.py|\btokens[ .<]|V6\.\d|HTTP \"|Vérifie VITE_",screens),[])

    def test_heading(self):
        for field,coded,others,expected in (
                ("Montant_HT",False,(),"Montant HT"),("Code_Magasin",False,(),"Code Magasin"),("Code_Magasin",True,(),"Magasin"),
                ("Code_Magasin",True,("Magasin",),"Code Magasin"),("ID_Client",True,(),"Client"),("Client_ID",True,(),"Client"),
                ("Référence du produit",True,(),"Produit"),("Code",True,(),"Code"),("Idée_Client",True,(),"Idée Client"),("_",False,(),"_")):
            with self.subTest(field=field,coded=coded,others=others):
                self.assertEqual(heading(field,coded,others),expected)
