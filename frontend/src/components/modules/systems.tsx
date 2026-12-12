"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { GAMP, HOSTING, IMPACT, SYSTEM_TYPES, VALIDATION_STATUSES } from "@/lib/constants";
import { useApi } from "@/lib/hooks";
import { useDirectory } from "@/components/gxp";
import { Button, Dialog, ErrorNote, Field, Input, Select, Textarea } from "@/components/ui";

const DEFAULTS = { name: "", system_type: "application", gamp_category: "4", gxp_relevant: "tbd", impact_type: "tbd", patient_safety_impact: "tbd", product_quality_impact: "tbd", data_integrity_impact: "tbd", criticality: "tbd", has_electronic_records: false, has_electronic_signatures: false, hosting_model: "on_premise", validation_status: "not_assessed" };
const EDITABLE = ["name", "site_id", "system_type", "gamp_category", "manufacturer", "supplier", "software_version", "hardware_version", "description", "intended_use", "business_process", "department", "gxp_relevant", "impact_type", "patient_safety_impact", "product_quality_impact", "data_integrity_impact", "criticality", "has_electronic_records", "has_electronic_signatures", "hosting_model", "infrastructure_dependencies", "system_owner_id", "process_owner_id", "validation_status", "last_validated_on", "next_periodic_review", "asset_tag", "calibration_due"];

export function SystemForm({ open, onClose, onSaved, existing }: { open: boolean; onClose: () => void; onSaved: () => void; existing?: any }) {
  const sites = useApi<any[]>(open ? "/sites" : null);
  const { users } = useDirectory();
  const [f, setF] = useState<any>(existing ?? DEFAULTS);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (open) setF(existing ?? DEFAULTS); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value === "" ? null : e.target.value });
  async function save() {
    setError(null);
    const body = Object.fromEntries(EDITABLE.filter((k) => k in f).map((k) => [k, f[k]]));
    try {
      if (existing) await api.patch(`/systems/${existing.id}`, { ...body, expected_version: existing.version, change_reason: reason || null });
      else await api.post("/systems", body);
      onSaved();
      onClose();
    } catch (e: any) { setError(e.message); }
  }
  const userOpts = users.map((u) => ({ value: u.id, label: u.full_name }));
  const S = (k: string, opts: any[], lbl: string, ph?: string) => <Field label={lbl}><Select value={f[k] ?? ""} onChange={set(k)} options={opts} placeholder={ph} /></Field>;
  const I = (k: string, lbl: string, type = "text") => <Field label={lbl}><Input type={type} value={f[k] ?? ""} onChange={set(k)} /></Field>;
  return (
    <Dialog open={open} onClose={onClose} title={existing ? `Edit ${existing.system_code}` : "Register system / equipment"} wide>
      <div className="grid grid-cols-3 gap-3">
        <div className="col-span-3"><ErrorNote error={error} /></div>
        <Field label="Name *" className="col-span-2"><Input value={f.name} onChange={set("name")} /></Field>
        {S("site_id", (sites.data ?? []).map((s) => ({ value: s.id, label: `${s.code} – ${s.name}` })), "Site", "—")}
        {S("system_type", SYSTEM_TYPES, "Type")}
        {S("gamp_category", GAMP, "GAMP 5 category")}
        {S("hosting_model", HOSTING, "Hosting")}
        {I("manufacturer", "Manufacturer")}
        {I("supplier", "Supplier")}
        {I("software_version", "Software version")}
        <Field label="Intended use" className="col-span-3"><Textarea rows={2} value={f.intended_use ?? ""} onChange={set("intended_use")} /></Field>
        {I("business_process", "Business process")}
        {I("department", "Department")}
        {I("asset_tag", "Asset tag")}
        <div className="col-span-3 mt-1 text-xs font-semibold uppercase tracking-wide text-slate-500">GxP classification</div>
        {S("gxp_relevant", ["yes", "no", "tbd"], "GxP relevant")}
        {S("impact_type", ["direct", "indirect", "none", "tbd"], "Impact type")}
        {S("criticality", IMPACT, "Criticality")}
        {S("patient_safety_impact", IMPACT, "Patient safety impact")}
        {S("product_quality_impact", IMPACT, "Product quality impact")}
        {S("data_integrity_impact", IMPACT, "Data integrity impact")}
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.has_electronic_records} onChange={set("has_electronic_records")} /> Electronic records</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.has_electronic_signatures} onChange={set("has_electronic_signatures")} /> Electronic signatures</label>
        <div />
        <div className="col-span-3 mt-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Ownership & lifecycle</div>
        {S("system_owner_id", userOpts, "System owner", "—")}
        {S("process_owner_id", userOpts, "Process owner", "—")}
        {S("validation_status", VALIDATION_STATUSES, "Validation status")}
        {I("last_validated_on", "Last validated", "date")}
        {I("next_periodic_review", "Next periodic review", "date")}
        {I("calibration_due", "Calibration due", "date")}
        <Field label="Infrastructure dependencies" className="col-span-3"><Input value={f.infrastructure_dependencies ?? ""} onChange={set("infrastructure_dependencies")} /></Field>
        {existing && <Field label="Reason for change" className="col-span-3" hint="Recorded in the audit trail"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>}
        <div className="col-span-3 flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.name}>Save</Button></div>
      </div>
    </Dialog>
  );
}
