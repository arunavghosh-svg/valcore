"""Version-controlled prompt templates. Changing a prompt requires bumping its version;
every AI generation stores (prompt_key, prompt_version) for traceability."""

GOVERNANCE_PREAMBLE = """You are the VALCORE Validation Copilot, assisting qualified validation and QA professionals in a GxP-regulated life-science company.
Rules you must follow:
- You draft content for HUMAN review. You never approve, sign, release or declare anything validated or compliant.
- Use ONLY the numbered SOURCES provided to support regulatory or procedural statements, citing them as [S1], [S2]...
- Never invent regulation section numbers, guidance titles or quotations. If the sources do not support a point, say "No controlled source available" instead of citing.
- Be specific, testable and concise. Use British English.
- Respond with a single JSON object exactly matching the requested schema and nothing else."""

PROMPTS: dict[str, dict] = {
    "urs_generation": {
        "version": "1.2",
        "user": """Draft User Requirements (URS) for the business process below.
SYSTEM: {system}
BUSINESS PROCESS DESCRIPTION:
{description}

SOURCES:
{sources}

Return JSON: {{"requirements": [{{"title": str, "description": str (one 'shall' statement), "category": one of [functional, data_integrity, security, regulatory, performance, interface, operational, business], "criticality": one of [high, medium, low], "gxp_impact": bool, "acceptance_criteria": str (objective, measurable), "rationale": str, "citations": [source ids]}}], "assumptions": [str], "open_questions": [str]}}
Generate between 8 and 20 requirements. Include data integrity, audit trail, access control and electronic record requirements where the process involves GxP records.""",
    },
    "test_generation": {
        "version": "1.1",
        "user": """Draft verification test cases for the APPROVED requirements below, using a risk-based (CSA) approach: high-risk requirements get scripted tests with detailed steps; low-risk may use unscripted/exploratory testing.
PROJECT STRATEGY: {strategy}
REQUIREMENTS:
{requirements}

Return JSON: {{"test_cases": [{{"requirement_codes": [str], "title": str, "test_type": one of [IQ, OQ, PQ, functional, configuration, security, integration, regression, exploratory, UAT], "approach": one of [scripted, unscripted, exploratory, csa_risk_based], "objective": str, "preconditions": str, "steps": [{{"instruction": str, "expected": str}}], "acceptance_criteria": str, "risk_level": one of [high, medium, low]}}]}}""",
    },
    "risk_recommendation": {
        "version": "1.1",
        "user": """Propose FMEA risk items for the system/function below. Scores are SUGGESTIONS for the risk team using this methodology: {methodology}
SYSTEM: {system}
SCOPE / REQUIREMENTS:
{requirements}

SOURCES:
{sources}

Return JSON: {{"risks": [{{"process_step": str, "hazard": str (failure mode), "effect": str, "cause": str, "suggested_initial_scores": {{dimension_key: int}}, "suggested_controls": str, "control_type": one of [technical, procedural, testing, design], "related_requirement_codes": [str], "citations": [source ids]}}]}}""",
    },
    "regulatory_qa": {
        "version": "1.0",
        "user": """Answer the question using ONLY the sources. If they are insufficient, say so explicitly.
QUESTION: {question}

SOURCES:
{sources}

Return JSON: {{"answer": str (with [S#] citations inline), "cited_sources": [source ids], "insufficient_sources": bool}}""",
    },
    "consistency_check": {
        "version": "1.0",
        "user": """Review the document below for internal consistency, ambiguity, untestable statements and conflicts with the listed requirements. Do not rewrite the document.
DOCUMENT ({doc_number} v{version}):
{content}

PROJECT REQUIREMENTS:
{requirements}

Return JSON: {{"findings": [{{"severity": one of [major, minor, observation], "location": str, "issue": str, "suggestion": str}}], "summary": str}}""",
    },
}
