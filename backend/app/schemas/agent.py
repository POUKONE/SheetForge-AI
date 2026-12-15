from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentRequest(BaseModel):

    message: str = Field(
        min_length=1,
        max_length=2000,
    )

    current_threshold: int = Field(
        ge=0,
        le=1_000_000,
    )

    rule_source: str = Field(
        min_length=1,
        max_length=150,
    )


class AgentDecision(BaseModel):

    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "change_threshold",
        "explain_rule",
        "clarify",
        "unsupported",
    ]

    proposed_threshold: int | None = Field(
        ge=0,
        le=1_000_000,
        strict=True,
    )


class TokenUsage(BaseModel):

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    api_calls: int = 1


class AgentResponse(BaseModel):

    model: str
    message: str
    action: str
    current_threshold: int
    proposed_threshold: int | None
    rule_source: str
    requires_human_review: bool
    usage: TokenUsage