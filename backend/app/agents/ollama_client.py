import os

import requests

from dotenv import load_dotenv
from pydantic import ValidationError

from backend.app.agents.provider import AIRefusal, ask_gemini, hosted
from backend.app.agents.prompts import SYSTEM_PROMPT

from backend.app.schemas.agent import (
    AgentDecision,
    TokenUsage,
)


load_dotenv()


OLLAMA_BASE_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://localhost:11434",
).rstrip("/")

OLLAMA_MODEL = os.getenv(
    "OLLAMA_MODEL",
    "qwen2.5:3b",
)

OLLAMA_TIMEOUT = int(
    os.getenv("OLLAMA_TIMEOUT", "120")
)


class OllamaError(Exception):
    """Raised when the local AI service fails."""


def ask_ollama(
    message: str,
    current_threshold: int,
) -> tuple[AgentDecision, TokenUsage]:

    payload = {
        "model": OLLAMA_MODEL,

        "messages": [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": (
                    f"Current threshold: {current_threshold}\n"
                    f"User request: {message}"
                ),
            },
        ],

        "format": AgentDecision.model_json_schema(),

        "stream": False,

        "options": {
            "temperature": 0,
            "num_predict": 128,
        },
    }

    try:

        response = (
            ask_gemini(payload, OLLAMA_TIMEOUT)
            if hosted()
            else requests.post(
                f"{OLLAMA_BASE_URL}/api/chat",
                json=payload,
                timeout=OLLAMA_TIMEOUT,
            )
        )

        response.raise_for_status()

        data = response.json()

        content = data["message"]["content"]

        decision = AgentDecision.model_validate_json(
            content
        )

        input_tokens = data.get("prompt_eval_count")
        output_tokens = data.get("eval_count")

        total_tokens = (
            input_tokens + output_tokens
            if input_tokens is not None
            and output_tokens is not None
            else None
        )

        usage = TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            api_calls=1,
        )

        return decision, usage

    except AIRefusal as error:

        raise OllamaError(str(error)) from error

    except requests.exceptions.Timeout as error:

        raise OllamaError(
            "L’IA n’a pas répondu à temps. Réessaie dans un instant."
        ) from error

    except requests.exceptions.ConnectionError as error:

        raise OllamaError(
            "Connexion à l’IA impossible. Réessaie dans un instant."
        ) from error

    except requests.exceptions.HTTPError as error:

        raise OllamaError(
            "Ollama a renvoyé une erreur. "
            "Vérifie que le modèle est installé."
        ) from error

    except (ValidationError, ValueError, KeyError, TypeError) as error:

        raise OllamaError(
            "L’IA a renvoyé une réponse inexploitable. Reformule ta demande."
        ) from error

    except requests.exceptions.RequestException as error:

        raise OllamaError(
            "La communication avec l’IA a échoué."
        ) from error