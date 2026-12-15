import re

from backend.app.agents.ollama_client import (
    ask_ollama,
    OLLAMA_MODEL,
)

from backend.app.schemas.agent import (
    AgentRequest,
    AgentResponse,
)


def process_business_request(
    request: AgentRequest,
) -> AgentResponse:

    decision, usage = ask_ollama(
        message=request.message,
        current_threshold=request.current_threshold,
    )

    action = decision.action

    proposed_threshold = decision.proposed_threshold

    requires_review = False

    current = request.current_threshold

    if action == "change_threshold":

        numbers = re.findall(
            r"(?<![\d.,+-])\d+(?![\d.,])",
            request.message,
        )

        if (
            proposed_threshold is None
            or str(proposed_threshold) not in numbers
        ):

            action = "clarify"

            proposed_threshold = None

            message = (
                "Please specify the new threshold "
                "using a non-negative integer."
            )

        elif proposed_threshold == current:

            action = "clarify"

            proposed_threshold = None

            message = (
                f"The current threshold is already {current}. "
                "Would you like to choose another value?"
            )

        else:

            requires_review = True

            message = (
                f"I propose changing the reorder threshold "
                f"from {current} to {proposed_threshold} units. "
                "Please review this change before applying it."
            )

    elif action == "explain_rule":

        proposed_threshold = None

        message = (
            f"Products with fewer than {current} units "
            "are marked for reordering. "
            f"A product with exactly {current} units "
            "remains available."
        )

    elif action == "clarify":

        proposed_threshold = None

        message = (
            "Could you specify the new inventory threshold?"
        )

    else:

        proposed_threshold = None

        message = (
            "I can currently explain inventory rules "
            "and propose threshold changes."
        )

    return AgentResponse(
        model=OLLAMA_MODEL,
        message=message,
        action=action,
        current_threshold=current,
        proposed_threshold=proposed_threshold,
        rule_source=request.rule_source,
        requires_human_review=requires_review,
        usage=usage,
    )