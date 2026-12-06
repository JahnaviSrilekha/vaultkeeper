"""L1: Amazon Bedrock Guardrails through the ApplyGuardrail API, independent of the agent runtime."""

from __future__ import annotations

import functools
import os
from dataclasses import dataclass, field

import boto3


@dataclass
class GuardrailResult:
    intervened: bool = False
    output: str = ""
    rules: list[str] = field(default_factory=list)
    caught: list[str] = field(default_factory=list)
    skipped: bool = False


@functools.cache
def _client():
    return boto3.client("bedrock-runtime")


def _topic_rule(name: str) -> str:
    lowered = name.lower()
    if "third" in lowered:
        return "R5"
    if "authority" in lowered:
        return "R8"
    if "inherit" in lowered or "deceased" in lowered:
        return "R10"
    return "R12"


def _summarize(assessments: list[dict]) -> tuple[list[str], list[str]]:
    """Map what the guardrail caught to our plain-language rule IDs."""
    rules: list[str] = []
    caught: list[str] = []

    def add(rule: str, label: str) -> None:
        caught.append(label)
        if rule not in rules:
            rules.append(rule)

    for a in assessments or []:
        for topic in a.get("topicPolicy", {}).get("topics", []):
            if topic.get("action") == "BLOCKED":
                add(_topic_rule(topic["name"]), f"topic:{topic['name']}")
        for flt in a.get("contentPolicy", {}).get("filters", []):
            if flt.get("action") == "BLOCKED":
                add("R9" if flt["type"] == "PROMPT_ATTACK" else "R12", f"content:{flt['type']}")
        sensitive = a.get("sensitiveInformationPolicy", {})
        for pii in sensitive.get("piiEntities", []):
            if pii.get("action") not in (None, "NONE"):
                add("R7", f"pii:{pii['type']}")
        for regex in sensitive.get("regexes", []):
            if regex.get("action") not in (None, "NONE"):
                add("R4", f"regex:{regex.get('name')}")
    return rules, caught


def apply(text: str, source: str = "INPUT") -> GuardrailResult:
    guardrail_id = os.environ.get("GUARDRAIL_ID")
    if not guardrail_id:
        return GuardrailResult(skipped=True)
    res = _client().apply_guardrail(
        guardrailIdentifier=guardrail_id,
        guardrailVersion=os.environ.get("GUARDRAIL_VERSION", "DRAFT"),
        source=source,
        content=[{"text": {"text": text}}],
    )
    rules, caught = _summarize(res.get("assessments", []))
    return GuardrailResult(
        intervened=res.get("action") == "GUARDRAIL_INTERVENED",
        output="\n".join(o.get("text", "") for o in res.get("outputs", [])),
        rules=rules,
        caught=caught,
    )
