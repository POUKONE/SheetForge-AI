"""Model for intent, local code for numbers, formula text and review."""
import re
from decimal import Decimal

from backend.app.agents.ollama_client import OLLAMA_MODEL, ask_ollama
from backend.app.agents.provider import model_name
from backend.app.schemas.agent import AgentRequest, AgentResponse

NUMBER = re.compile(r"(?<![\w.,+\-])[+\-−]?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d+)?(?!\d|[.,]\d)")


def _matches(text, current, proposed):
    if proposed is None or proposed == current:
        return False
    if re.search(r"\b(by|plus|moins|ou|or|entre|between)\b|%", text, re.I):
        return False
    if (re.search(r"\b(?:augmente|réduis|diminue|baisse|relève|abaisse|hausse)\b.*?\bde\s+[-+−]?\d", text, re.I)
            and not re.search(r"\bà\s+[-+−]?\d", text, re.I)):
        return False
    numbers = [Decimal("".join(n.split()).replace(",", ".").replace("−", "-"))
               for n in NUMBER.findall(text)]
    target = Decimal(str(proposed))
    return numbers in ([target], [Decimal(str(current)), target])


def process_business_request(request: AgentRequest, rule=None, language="auto") -> AgentResponse:
    decision, usage = ask_ollama(message=request.message, current_threshold=request.current_threshold)
    current = request.current_threshold
    action = decision.action
    proposed = decision.proposed_threshold
    fr = language == "fr" or (language == "auto" and bool(re.search(
        r"[àâçéèêëîïôùû]|\b(le|la|les|un|une|seuil|passe|explique|fixe|augmente|baisse|mets|montre|quel|quelle|combien|donne|changez|simule)\b",
        request.message, re.I)))
    if action == "change_threshold" and not _matches(request.message, current, proposed):
        action = "clarify"
    if action != "change_threshold":
        proposed = None

    label = rule["source_column"] if rule else request.rule_source
    if action == "change_threshold":
        message = (f"Je propose de faire passer le seuil de « {label} » de {current} à {proposed}. "
                   "Vérifiez les effets avant validation." if fr else
                   f"Proposed threshold for {label}: {current} → {proposed}. Review before applying.")
    elif action == "explain_rule":
        if rule:
            condition = f'{label} {rule["operator"]} {current}'
            yes, no = rule["true_value"], rule["false_value"]
            output = rule["target_column"]
            message = (f"Si {condition}, « {output} » vaut « {yes} ». Sinon, « {no} »." if fr
                       else f"If {condition}, {output} is {yes}. Otherwise, {no}.")
        else:
            message = (f"Seuil indiqué : {current}. Joignez le classeur via /api/agent/workbook pour vérifier la formule." if fr
                       else f"Provided threshold: {current}. Upload the file to /api/agent/workbook to verify the formula.")
    elif action == "clarify":
        message = ("Précisez une seule nouvelle valeur absolue, différente du seuil actuel." if fr
                   else "Specify one new absolute threshold different from the current value.")
    else:
        message = ("Je peux expliquer une règle ou simuler un seuil." if fr
                   else "I can explain a rule or preview a threshold change.")
    return AgentResponse(model=model_name(OLLAMA_MODEL), message=message, action=action,
                         current_threshold=current, proposed_threshold=proposed,
                         rule_source=request.rule_source, requires_human_review=action == "change_threshold",
                         usage=usage)
