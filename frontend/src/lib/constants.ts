// Mirrors backend enumerations (backend remains the source of validation).
export const SYSTEM_TYPES = ["application", "infrastructure", "equipment", "instrument", "interface", "facility", "utility"];
export const GAMP = ["1", "3", "4", "5", "na"];
export const IMPACT = ["high", "medium", "low", "none", "tbd"];
export const VALIDATION_STATUSES = ["not_assessed", "not_required", "planned", "in_validation", "validated", "requires_revalidation", "retired"];
export const HOSTING = ["on_premise", "saas", "iaas", "paas", "hybrid", "standalone"];
export const STRATEGIES = ["csv_traditional", "csa_risk_based", "cqv", "equipment_qualification", "process_validation", "cleaning_validation", "method_validation", "hybrid"];
export const SPEC_TYPES = ["URS", "FRS", "SRS", "CS", "DS", "TR"];
export const REQ_CATEGORIES = ["functional", "data_integrity", "security", "regulatory", "performance", "interface", "operational", "technical", "business"];
export const TEST_TYPES = ["IQ", "OQ", "PQ", "functional", "configuration", "security", "integration", "regression", "exploratory", "UAT"];
export const TEST_APPROACHES = ["scripted", "unscripted", "exploratory", "csa_risk_based"];
export const LEVELS = ["low", "medium", "high", "critical"];
export const CRITICALITY = ["high", "medium", "low"];
export const SEVERITY = ["minor", "major", "critical"];
