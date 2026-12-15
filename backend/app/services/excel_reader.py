from io import BytesIO
from zipfile import BadZipFile, ZipFile

import pandas as pd
from openpyxl import load_workbook


MAX_FILE_SIZE = 5_000_000
MAX_ROWS = 1000
MAX_COLUMNS = 64
MAX_SHEETS = 10
MAX_UNCOMPRESSED_SIZE = 25_000_000


def validate_excel_file(
    filename: str,
    content: bytes,
) -> None:

    if not filename.lower().endswith(".xlsx"):
        raise ValueError("Only .xlsx files are supported.")

    if not content:
        raise ValueError("The uploaded file is empty.")

    if len(content) > MAX_FILE_SIZE:
        raise ValueError("File size exceeds 5 MB.")

    try:
        with ZipFile(BytesIO(content)) as archive:

            total_size = sum(
                item.file_size for item in archive.infolist()
            )

            if total_size > MAX_UNCOMPRESSED_SIZE:
                raise ValueError(
                    "The decompressed workbook is too large."
                )

            if "xl/workbook.xml" not in archive.namelist():
                raise ValueError("Invalid Excel workbook.")

    except BadZipFile as exc:
        raise ValueError(
            "The Excel file is corrupted or invalid."
        ) from exc


def read_excel_file(
    filename: str,
    content: bytes,
) -> dict[str, pd.DataFrame]:

    validate_excel_file(filename, content)

    workbook = load_workbook(
        BytesIO(content),
        read_only=True,
        data_only=False,
        keep_links=False,
    )

    sheets = {}
    total_rows = 0

    try:
        if len(workbook.worksheets) > MAX_SHEETS:
            raise ValueError("Too many worksheets.")

        for sheet in workbook.worksheets:

            sheet.reset_dimensions()

            rows = []

            for row_number, row in enumerate(
                sheet.iter_rows(values_only=True),
                start=1,
            ):
                if len(row) > MAX_COLUMNS:
                    raise ValueError(
                        f"{sheet.title}: too many columns."
                    )

                if row_number > MAX_ROWS + 1:
                    raise ValueError(
                        f"{sheet.title}: row limit exceeded."
                    )

                rows.append(row)

            if not rows:
                continue

            width = max(len(row) for row in rows)

            headers = [
                str(value).strip() if value is not None else ""
                for value in rows[0]
            ]

            if len(headers) != width or not all(headers):
                raise ValueError(
                    f"{sheet.title}: missing column names."
                )

            if len(set(headers)) != len(headers):
                raise ValueError(
                    f"{sheet.title}: duplicate column names."
                )

            data = [
                list(row) + [None] * (width - len(row))
                for row in rows[1:]
            ]

            dataframe = pd.DataFrame(
                data,
                columns=headers,
                dtype=object,
            )

            total_rows += len(dataframe)

            if total_rows > MAX_ROWS:
                raise ValueError(
                    "Workbook exceeds 1,000 data rows."
                )

            sheets[sheet.title] = dataframe

        if not sheets:
            raise ValueError("No readable worksheets found.")

        return sheets

    finally:
        workbook.close()