"""Configurable risk scoring and GxP assessment evaluation (no hardcoded models)."""
from __future__ import annotations

from app.services.common import bad_request

LEVEL_ORDER = ["low", "medium", "high", "critical"]


def validate_methodology(method_type: str, dimensions: list, levels: list, matrix: dict) -> None:
    if method_type not in ("product", "sum", "matrix"):
        raise bad_request("method_type must be product, sum or matrix")
    if not dimensions:
        raise bad_request("At least one scoring dimension is required")
    for d in dimensions:
        if not d.get("key") or not d.get("scale"):
            raise bad_request("Each dimension needs a key and a scale")
        for s in d["scale"]:
            if "value" not in s or "label" not in s:
                raise bad_request(f"Scale entries in '{d['key']}' need value and label")
    if method_type in ("product", "sum"):
        if not levels:
            raise bad_request("Score-to-level thresholds are required")
        for lv in levels:
            if not {"level", "min", "max"} <= set(lv):
                raise bad_request("Each level needs level, min and max")
    else:
        if len(dimensions) != 2 or not matrix:
            raise bad_request("Matrix methodology requires exactly two dimensions and a matrix")


def score(methodology: dict, scores: dict) -> tuple[int | None, str | None]:
    """Return (numeric score, level) for a set of dimension values."""
    if not scores:
        return None, None
    dims = methodology["dimensions"]
    values: list[int] = []
    for d in dims:
        if d["key"] not in scores or scores[d["key"]] in (None, ""):
            raise bad_request(f"Missing score for '{d.get('label', d['key'])}'")
        v = int(scores[d["key"]])
        allowed = {int(s["value"]) for s in d["scale"]}
        if v not in allowed:
            raise bad_request(f"Invalid value {v} for '{d.get('label', d['key'])}' (allowed: {sorted(allowed)})")
        values.append(v)
    mt = methodology["method_type"]
    if mt == "matrix":
        level = (methodology.get("matrix") or {}).get(str(values[0]), {}).get(str(values[1]))
        if level is None:
            raise bad_request("Risk matrix has no entry for this combination")
        return values[0] * values[1], level
    total = 1
    if mt == "product":
        for v in values:
            total *= v
    else:
        total = sum(values)
    for lv in methodology["levels"]:
        if int(lv["min"]) <= total <= int(lv["max"]):
            return total, lv["level"]
    raise bad_request(f"Score {total} is outside the configured level thresholds")


def is_acceptable(methodology: dict, level: str | None) -> bool:
    if level is None:
        return False
    max_level = (methodology.get("acceptance_rule") or {}).get("max_acceptable_level", "low")
    try:
        return LEVEL_ORDER.index(level) <= LEVEL_ORDER.index(max_level)
    except ValueError:
        return False


# ---------------------------------------------------------------- GxP assessment
def evaluate_assessment(template: dict, answers: dict) -> dict:
    """Evaluate a GxP assessment questionnaire using the template's configured rules.

    template.scoring:
      gxp_trigger_questions: [keys]  -> any 'yes' => GxP relevant
      thresholds: [{"min": 0, "criticality": "low"}, ...]  (score -> criticality)
      field_rules: {"patient_safety_impact": {"question": "ps", "map": {"yes": "high", "no": "none"}}, ...}
      impact_type_rule: {"direct_if_any": [keys]}
      er_question / es_question: keys mapping to e-record / e-signature applicability
    """
    questions = {q["key"]: q for q in template.get("questions", [])}
    scoring = template.get("scoring", {})
    missing = [q["text"] for q in questions.values() if q.get("required", True) and answers.get(q["key"]) in (None, "")]
    if missing:
        raise bad_request(f"Unanswered questions: {'; '.join(missing[:5])}")
    total = 0
    for key, q in questions.items():
        ans = answers.get(key)
        for opt in q.get("options", []):
            if opt["value"] == ans:
                total += int(opt.get("score", 0))
    gxp = any(answers.get(k) == "yes" for k in scoring.get("gxp_trigger_questions", []))
    criticality = "none"
    for th in sorted(scoring.get("thresholds", []), key=lambda t: t["min"]):
        if total >= th["min"]:
            criticality = th["criticality"]
    if not gxp:
        criticality = "none"
    result: dict = {"score": total, "gxp_relevant": gxp, "criticality": criticality, "template_rules_version": template.get("template_version")}
    for field, rule in scoring.get("field_rules", {}).items():
        result[field] = rule.get("map", {}).get(answers.get(rule.get("question")), rule.get("default", "tbd"))
    direct = scoring.get("impact_type_rule", {}).get("direct_if_any", [])
    result["impact_type"] = "none" if not gxp else ("direct" if any(answers.get(k) == "yes" for k in direct) else "indirect")
    if scoring.get("er_question"):
        result["has_electronic_records"] = answers.get(scoring["er_question"]) == "yes"
    if scoring.get("es_question"):
        result["has_electronic_signatures"] = answers.get(scoring["es_question"]) == "yes"
    # Suggested validation approach — a recommendation for human decision, not an automated approval.
    rec = scoring.get("approach_recommendation", {})
    result["recommended_approach"] = rec.get(criticality, "Determine approach per Validation Master Plan")
    return result
