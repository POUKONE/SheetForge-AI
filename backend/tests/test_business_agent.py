from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.main import app

from backend.app.agents.business_agent import (
    process_business_request,
)

from backend.app.agents.ollama_client import OllamaError

from backend.app.schemas.agent import (
    AgentRequest,
    AgentDecision,
    TokenUsage,
)


client = TestClient(app)

MOCK_PATH = "backend.app.agents.business_agent.ask_ollama"


def create_request(message: str):

    return AgentRequest(
        message=message,
        current_threshold=10,
        rule_source="Products!E2",
    )


def mock_response(action: str, threshold=None):

    decision = AgentDecision(
        action=action,
        proposed_threshold=threshold,
    )

    usage = TokenUsage(
        input_tokens=370,
        output_tokens=21,
        total_tokens=391,
        api_calls=1,
    )

    return decision, usage


@patch(MOCK_PATH)
def test_change_threshold(mock_ollama):

    mock_ollama.return_value = mock_response(
        "change_threshold", 15
    )

    request = create_request(
        "Change the threshold to 15"
    )

    result = process_business_request(request)

    assert result.action == "change_threshold"
    assert result.current_threshold == 10
    assert result.proposed_threshold == 15
    assert result.requires_human_review is True

    mock_ollama.assert_called_once()


@patch(MOCK_PATH)
def test_french_request(mock_ollama):

    mock_ollama.return_value = mock_response(
        "change_threshold", 25
    )

    request = create_request(
        "Passe le seuil de stock à 25 unités"
    )

    result = process_business_request(request)

    assert result.proposed_threshold == 25
    assert result.requires_human_review is True


@patch(MOCK_PATH)
def test_explain_rule(mock_ollama):

    mock_ollama.return_value = mock_response(
        "explain_rule"
    )

    request = create_request(
        "Explain the current rule"
    )

    result = process_business_request(request)

    assert result.action == "explain_rule"
    assert result.proposed_threshold is None
    assert result.requires_human_review is False


@patch(MOCK_PATH)
def test_ambiguous_request(mock_ollama):

    mock_ollama.return_value = mock_response(
        "clarify"
    )

    request = create_request(
        "Increase the threshold"
    )

    result = process_business_request(request)

    assert result.action == "clarify"
    assert result.proposed_threshold is None


@patch(MOCK_PATH)
def test_unsupported_request(mock_ollama):

    mock_ollama.return_value = mock_response(
        "unsupported"
    )

    request = create_request(
        "Delete all products"
    )

    result = process_business_request(request)

    assert result.action == "unsupported"
    assert result.requires_human_review is False


@patch(MOCK_PATH)
def test_hallucinated_threshold(mock_ollama):

    mock_ollama.return_value = mock_response(
        "change_threshold", 500
    )

    request = create_request(
        "Change the threshold to 15"
    )

    result = process_business_request(request)

    assert result.action == "clarify"
    assert result.proposed_threshold is None
    assert result.requires_human_review is False


@patch(MOCK_PATH)
def test_same_threshold(mock_ollama):

    mock_ollama.return_value = mock_response(
        "change_threshold", 10
    )

    request = create_request(
        "Change the threshold to 10"
    )

    result = process_business_request(request)

    assert result.action == "clarify"
    assert result.proposed_threshold is None


@patch(MOCK_PATH)
def test_token_usage(mock_ollama):

    mock_ollama.return_value = mock_response(
        "change_threshold", 15
    )

    request = create_request(
        "Change the threshold to 15"
    )

    result = process_business_request(request)

    assert result.usage.input_tokens == 370
    assert result.usage.output_tokens == 21
    assert result.usage.total_tokens == 391
    assert result.usage.api_calls == 1


@patch(MOCK_PATH)
def test_rule_traceability(mock_ollama):

    mock_ollama.return_value = mock_response(
        "change_threshold", 15
    )

    result = process_business_request(
        create_request("Change the threshold to 15")
    )

    assert result.rule_source == "Products!E2"


@patch(MOCK_PATH)
def test_agent_endpoint(mock_ollama):

    mock_ollama.return_value = mock_response(
        "change_threshold", 15
    )

    response = client.post(
        "/api/agent/chat",
        json={
            "message": "Change the threshold to 15",
            "current_threshold": 10,
            "rule_source": "Products!E2",
        },
    )

    assert response.status_code == 200
    assert response.json()["proposed_threshold"] == 15


@patch(MOCK_PATH)
def test_ollama_unavailable(mock_ollama):

    mock_ollama.side_effect = OllamaError(
        "Unable to connect to Ollama."
    )

    response = client.post(
        "/api/agent/chat",
        json={
            "message": "Change the threshold to 15",
            "current_threshold": 10,
            "rule_source": "Products!E2",
        },
    )

    assert response.status_code == 503


def test_invalid_threshold():

    response = client.post(
        "/api/agent/chat",
        json={
            "message": "Change the threshold",
            "current_threshold": -10,
            "rule_source": "Products!E2",
        },
    )

    assert response.status_code == 422