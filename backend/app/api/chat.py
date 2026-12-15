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