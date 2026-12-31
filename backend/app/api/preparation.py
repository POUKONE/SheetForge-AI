"""Stateless previews. Only the browser can promote a candidate to a working copy."""
from base64 import b64encode
from datetime import datetime, date
from io import BytesIO
from math import isfinite
from typing import Literal
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError
import re

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from ..services.excel_reader import MAX_FILE_SIZE, read_excel_file
from ..services.records import identity

router = APIRouter()


def display(v):
    if isinstance(v, datetime) and v.time() == datetime.min.time():
        return v.date().isoformat()
    return "" if v is None else str(v)


def change(old, op, value):
    if op != "cell":
        if not isinstance(old, str):
            return old
        s = " ".join(old.split())
        if op == "date":
            for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(s, fmt)
                except ValueError:
                    pass
            raise ValueError(f"Date non reconnue ({s[:40]}). Formats JJ/MM/AAAA ou AAAA-MM-JJ.")
        return {"trim": s, "title": s.title(), "upper": s.upper()}[op]
    if value == display(old):
        return old
    if not value.strip():
        return None
    if type(old) in (float, int):
        v = float(value.replace(",", "."))
        if not isfinite(v):
            raise ValueError("Nombre invalide.")
        return v
    if isinstance(old, bool):
        if value.lower() not in ("true", "false", "vrai", "faux"):
            raise ValueError("Saisis vrai ou faux.")
        return value.lower() in ("true", "vrai")
    if isinstance(old, date):
        return datetime.fromisoformat(value)
    return value


@router.post("/prepare")
def prepare(file: UploadFile = File(...), sheet: str = Form(...),
            header_row: int | None = Form(None, ge=0), page: int = Form(0, ge=0),
            op: Literal["view","cell","trim","upper","title","date"] = Form("view"),
            col: int = Form(1, ge=1), row: int = Form(0, ge=0),
            value: str = Form("", max_length=32767)):
    raw = file.file.read(MAX_FILE_SIZE + 1)
    name = file.filename or ""
    try:
        frames = read_excel_file(name, raw, header_row=header_row)
        if sheet not in frames:
            raise ValueError("Feuille indisponible.")
        f = frames[sheet]
        ids = f.attrs["excel_rows"]
        if op == "view":
            start = page * 50
            return dict(columns=list(f.columns), total=len(f), header=f.attrs["header_row"],
                        rows=[dict(line=ids[i], cells=list(map(display, f.iloc[i])))
                              for i in range(start, min(start + 50, len(f)))])
        if col > len(f.columns) or (op == "cell" and row not in ids):
            raise ValueError("Sélectionne une cellule de données hors en-tête.")
        label = f.columns[col-1]
        if identity(label) or any(f[label].is_unique and other[label].isin(f[label]).all() for n, other in frames.items()
                                  if n != sheet and label in other and len(other)):
            raise ValueError("Clé potentielle protégée. Vérifie les relations avant modification.")
        book = load_workbook(BytesIO(raw), data_only=False)
        ws = book[sheet]
        if ws.protection.sheet:
            raise ValueError("Feuille protégée.")
        changes = []
        skipped = 0
        for line in ([row] if op == "cell" else ids):
            cell = ws.cell(line, col)
            if isinstance(cell, MergedCell) or cell.data_type in ("f", "e") or any(
                    cell.coordinate in area for area in ws.merged_cells.ranges):
                if op == "cell":
                    raise ValueError("Formule, erreur ou cellule fusionnée protégée.")
                skipped += 1
                continue
            old = cell.value
            new = change(old, op, value)
            if old == new:
                continue
            if isinstance(new, str) and (new.lstrip().startswith("=") or len(new)>32767):
                raise ValueError("Texte trop long ou formule interdite.")
            cell.value = new
            if isinstance(new, str):
                cell.data_type = "s"
            changes.append(dict(address=get_column_letter(col)+str(line), before=display(old), after=display(new)))
        preview = dict(count=len(changes), skipped=skipped, examples=changes[:10], candidate=None)
        if changes:
            if book.calculation:
                book.calculation.fullCalcOnLoad = True
            output = BytesIO()
            book.save(output)
            content = output.getvalue()
            updated = read_excel_file(name, content, header_row=header_row)
            if sheet not in updated or updated[sheet].attrs["excel_rows"] != ids or list(updated[sheet]) != list(f):
                raise ValueError("Cette modification ferait disparaître une ligne ou une colonne.")
            preview["candidate"] = b64encode(content).decode("ascii")
        return preview
    except (ValueError, KeyError, TypeError, BadZipFile, ParseError, InvalidFileException, OverflowError) as e:
        raise HTTPException(422, str(e) if isinstance(e, ValueError) else "Impossible de préparer cette copie.") from e
