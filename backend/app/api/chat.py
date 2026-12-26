from typing import Literal
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError
from fastapi import File, Form, UploadFile
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from backend.app.api.simulation import _locate, _read_rule, simulate
from backend.app.schemas.agent import WorkbookRequest
from backend.app.services.excel_reader import MAX_FILE_SIZE, read_excel_file
from backend.app.services.data_profiler import profile_workbook
from fastapi import APIRouter, HTTPException

from backend.app.agents.business_agent import (
    process_business_request,
)

from backend.app.agents.ollama_client import (
    OllamaError,
)

from backend.app.schemas.agent import (
    AgentRequest,
    AgentResponse,
)


router = APIRouter(
    prefix="/api/agent",
    tags=["AI Business Agent"],
)


@router.post(
    "/chat",
    response_model=AgentResponse,
)
def chat_with_agent(
    request: AgentRequest,
):

    try:

        return process_business_request(request)

    except OllamaError as error:

        raise HTTPException(
            status_code=503,
            detail=str(error),
        ) from error


def _choices(sheets):
    """Offer one representative per distinct same-row rule, never guess between rules."""
    choices = {}
    for name, frame in sheets.items():
        for line, values in zip(frame.attrs["excel_rows"], frame.itertuples(index=False, name=None)):
            for col, value in enumerate(values, 1):
                if not isinstance(value, str) or not value.startswith("="):
                    continue
                try:
                    rule = _read_rule(value, line, col, len(frame.columns))
                except ValueError:
                    continue
                key = (name, col, tuple(rule.items()))
                if key not in choices:
                    choices[key] = {"rule_source": f"{name}!{get_column_letter(col)}{line}",
                                    "column": frame.columns[rule["source_index"] - 1],
                                    "operator": rule["operator"], "threshold": rule["current_threshold"]}
                    if len(choices) >= 50:
                        return list(choices.values())
    return list(choices.values())


@router.post("/workbook")
def chat_workbook(
    file: UploadFile = File(...),
    message: str = Form(..., min_length=1, max_length=2000),
    rule_source: str | None = Form(None, max_length=150),
    language: Literal["fr", "en"] = Form("fr"),
    header_row: int | None = Form(None, ge=0, description="Blank: automatic. 0: no headers. Otherwise Excel row number."),
):
    """Explain or preview one rule. No worksheet rows are sent to the model."""
    content = file.file.read(MAX_FILE_SIZE + 1)
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(413, "Le fichier dépasse 5 Mo.")
    try:
        sheets = read_excel_file(file.filename or "", content, header_row=header_row)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (BadZipFile, ParseError, InvalidFileException, KeyError, IndexError, EOFError) as exc:
        raise HTTPException(422, "Le fichier Excel est endommagé ou invalide.") from exc

    report = {name: {"header_row": f.attrs["header_row"], "header_edits": f.attrs["header_edits"]}
              for name, f in sheets.items()}
    source = (rule_source or "").strip()
    if not source or source == "string":
        choices = _choices(sheets)
        if len(choices) != 1:
            if choices:
                text = ("Plusieurs règles détectées. Choisissez une cellule dans rule_source."
                        if language == "fr" else "Select a rule_source from the listed cells.")
            else:
                text = ("Aucune règle IF/SI simple détectée. Voici le profil des données."
                        if language == "fr" else "No supported rule. Here is the data profile.")
            return {"action": "clarify" if choices else "profile", "message": text,
                    "choices": choices, "data_profile": None if choices else profile_workbook(sheets),
                    "import_report": report, "applied": False, "requires_human_review": True,
                    "usage": {"api_calls": 0}}
        source = choices[0]["rule_source"]
    try:
        _, frame, line, target = _locate(sheets, source)
        formula = frame.iat[frame.attrs["excel_rows"].index(line), target - 1]
        rule = _read_rule(formula, line, target, len(frame.columns))
        rule.update(source_column=frame.columns[rule["source_index"] - 1],
                    target_column=frame.columns[target - 1])
        request = WorkbookRequest(message=message, rule_source=source,
                                  current_threshold=rule["current_threshold"])
        answer = process_business_request(request, rule=rule, language=language)
        preview = None
        if answer.action == "change_threshold":
            preview = simulate(sheets, source, answer.proposed_threshold)
        return {**answer.model_dump(), "business_rule": rule, "original_formula": formula,
                "import_report": report, "simulation": preview, "applied": False}
    except OllamaError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


from backend.app.api.questions import router as questions_router
router.include_router(questions_router)
