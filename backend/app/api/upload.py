from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from fastapi import (
    APIRouter, Form,
    UploadFile,
    File,
    HTTPException,
)

from openpyxl.utils.exceptions import InvalidFileException

from backend.app.schemas.workbook import (
    WorkbookAnalysisResponse,
)

from backend.app.services.excel_reader import (
    MAX_FILE_SIZE,
)

from backend.app.services.workbook_analyzer import (
    analyze_workbook,
)


router = APIRouter(
    prefix="/api/workbooks",
    tags=["Workbook Analysis"],
)


@router.post(
    "/analyze",
    response_model=WorkbookAnalysisResponse,
)
def analyze_excel(
    file: UploadFile = File(...),
    header_row: int | None = Form(None, ge=0, description="Blank: first nonempty row. 0: no headers. Otherwise Excel row number, all sheets."),
):
    """
    Upload and analyze an Excel workbook.

    Detect data quality issues, formulas
    and relationships between worksheets.
    """

    filename = file.filename or ""

    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=400,
            detail="Only .xlsx files are supported.",
        )

    content = file.file.read(MAX_FILE_SIZE + 1)

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="File size exceeds 5 MB.",
        )

    if not content:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty.",
        )

    try:
        return analyze_workbook(
            filename=filename,
            content=content, header_row=header_row,
        )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error

    except (
        BadZipFile,
        InvalidFileException,
        ParseError,
        KeyError,
        SyntaxError,
    ) as error:
        raise HTTPException(
            status_code=422,
            detail="Invalid or corrupted Excel workbook.",
        ) from error

from .preparation import router as preparation_router
router.include_router(preparation_router)
