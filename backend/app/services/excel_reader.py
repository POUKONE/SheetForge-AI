from io import BytesIO
from zipfile import BadZipFile, ZipFile

import pandas as pd
from openpyxl import load_workbook


MAX_FILE_SIZE = 5_000_000
MAX_ROWS = 10_000
MAX_COLUMNS = 64
MAX_SHEETS = 10
MAX_UNCOMPRESSED_SIZE = 64_000_000


def validate_excel_file(
    filename: str,
    content: bytes,
) -> None:

    if not filename.lower().endswith(".xlsx"):
        raise ValueError("Seuls les fichiers .xlsx sont acceptés.")

    if not content:
        raise ValueError("Le fichier est vide.")

    if len(content) > MAX_FILE_SIZE:
        raise ValueError("Le fichier dépasse 5 Mo.")

    try:
        with ZipFile(BytesIO(content)) as archive:

            total_size = sum(
                item.file_size for item in archive.infolist()
            )

            if total_size > MAX_UNCOMPRESSED_SIZE:
                raise ValueError(
                    "Le classeur est trop volumineux une fois décompressé."
                )

            if "xl/workbook.xml" not in archive.namelist():
                raise ValueError("Ce fichier n’est pas un classeur Excel valide.")

    except BadZipFile as exc:
        raise ValueError(
            "Le fichier Excel est endommagé ou invalide."
        ) from exc


def _headers(values, width):
    """Preserve existing names and Excel column positions."""
    from openpyxl.utils import get_column_letter
    originals = [str(x).strip() if x is not None else "" for x in values]
    originals.extend([""] * (width - len(originals)))
    reserved = {x.casefold() for x in originals}
    seen, names, edits = set(), [], []
    for i, original in enumerate(originals, 1):
        col = get_column_letter(i)
        name = original
        if not original or original.casefold() in seen:
            base = original or f"Colonne_{col}"
            name = base
            suffix = 2
            while name.casefold() in reserved or name.casefold() in seen:
                name = f"{base}_{suffix}"
                suffix += 1
            edits.append({"column": col, "original": original, "assigned": name})
        seen.add(name.casefold())
        names.append(name)
    return names, edits


def read_excel_file(filename: str, content: bytes, *, on_formula=None, header_row: int | None = None):
    """Read each worksheet once. Keep original Excel addresses across blank rows."""
    validate_excel_file(filename, content)
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
    sheets = {}
    total = 0
    try:
        if len(workbook.worksheets) > MAX_SHEETS:
            raise ValueError(f"Le classeur dépasse {MAX_SHEETS} feuilles.")
        for sheet in workbook.worksheets:
            sheet.reset_dimensions()
            rows, numbers = [], []
            header = [] if header_row == 0 else None
            header_line = 0
            width = 0
            line_seen = False
            for line, cells in enumerate(sheet.iter_rows(), 1):
                if cells:
                    line_seen = True
                if header_row and line < header_row:
                    continue
                values = [cell.value for cell in cells]
                while values and (values[-1] is None or
                                  isinstance(values[-1], str) and not values[-1].strip()):
                    values.pop()
                if not values:
                    if header_row == line:
                        raise ValueError(f"{sheet.title}: en-tête vide à la ligne {line}.")
                    continue
                if len(values) > MAX_COLUMNS:
                    raise ValueError(f"{sheet.title}: maximum {MAX_COLUMNS} colonnes.")
                width = max(width, len(values))
                if header is None:
                    header, header_line = values, line
                    continue
                total += 1
                if total > MAX_ROWS:
                    raise ValueError(
                        f"{sheet.title}, ligne {line} : maximum 10 000 lignes de données "
                        "pour le classeur entier, hors en-têtes et lignes vides."
                    )
                rows.append(values)
                numbers.append(line)
                if on_formula is not None:
                    for cell in cells[:len(values)]:
                        if cell.data_type == "f":
                            on_formula(sheet.title, cell)
            if header is None or not width:
                if header_row and line_seen:
                    raise ValueError(f"{sheet.title}: ligne d’en-tête introuvable.")
                continue
            names, edits = _headers(header, width)
            for values in rows:
                values.extend([None] * (width - len(values)))
            frame = pd.DataFrame(rows, columns=names, dtype=object)
            frame.attrs.update(excel_rows=tuple(numbers), header_row=header_line, header_edits=edits)
            sheets[sheet.title] = frame
        if not sheets:
            raise ValueError("Aucune feuille lisible dans ce classeur.")
        return sheets
    finally:
        workbook.close()
