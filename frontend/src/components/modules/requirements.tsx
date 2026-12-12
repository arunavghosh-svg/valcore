"use client";
import { useEffect, useState } from "react";
import { Plus, Send } from "lucide-react";
import { api, label } from "@/lib/api";
import { CRITICALITY, LEVELS, REQ_CATEGORIES, SPEC_TYPES } from "@/lib/constants";
import { useApi, useMe } from "@/lib/hooks";
import { SignatureList, TraceGraph, useDirectory, VersionHistory, WorkflowPanel } from "@/components/gxp";
import { AIBadge, Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, Input, RiskLevel, Select, Spinner, Table, Tabs, Td, Textarea } from "@/components/ui";

export function RequirementsModule({ projectId, openId }: { projectId: string; openId?: string | null }) {
  const { can } = useMe();
  const [spec, setSpec] = useState("");
  const [status, setStatus] = useState("");
  const qs = new URLSearchParams({ project_id: projectId, ...(spec && { spec_type: spec }), ...(status && { status }) });
  const { data, error, reload } = useApi<any[]>(`/requirements?${qs}`);
  const [creating, setCreating] = useState(false);
  const [selected, setSelected] = useState<string | null>(openId ?? null);
  const [msg, setMsg] = useState<string | null>(null);
  const drafts = (data ?? []).filter((r) => r.status === "draft");

  async function submitDrafts() {
    setMsg(null);
    try {
      const res = await api.post("/workflows/submit-bulk", { entity_type: "requirement", entity_ids: drafts.map((d) => d.id) });
      setMsg(`${Array.isArray(res) ? res.length : drafts.length} requirement(s) submitted for approval.`);
      reload();
    } catch (e: any) {
      setMsg(e.message);
    }
  }
  return (
    <Card>
      <CardHeader
        title="Requirements"
        description="URS / FRS / design specifications with criticality, GxP impact and controlled change."
        actions={
          <>
            {can("requirement.write") && drafts.length > 0 && <Button size="sm" variant="outline" onClick={submitDrafts}><Send size={13} /> Submit {drafts.length} draft(s)</Button>}
            {can("requirement.write") && <Button size="sm" onClick={() => setCreating(true)}><Plus size={13} /> New requirement</Button>}
          </>
        }
      />
      <div className="flex gap-2 border-b border-slate-100 p-3">
        <Select className="w-40" value={spec} onChange={(e) => setSpec(e.target.value)} placeholder="All spec types" options={SPEC_TYPES} />
        <Select className="w-40" value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All statuses" options={["draft", "in_review", "approved", "rejected", "obsolete"]} />
      </div>
      {msg && <div className="border-b border-slate-100 px-4 py-2 text-xs text-slate-700">{msg}</div>}
      <ErrorNote error={error} />
      {!data ? <Spinner /> : (
        <Table head={["ID", "Requirement", "Category", "Criticality", "GxP", "Risk", "Links", "Status"]} empty={!data.length}>
          {data.map((r) => (
            <tr key={r.id} className="cursor-pointer hover:bg-slate-50" onClick={() => setSelected(r.id)}>
              <Td className="whitespace-nowrap font-mono text-xs">{r.req_code}</Td>
              <Td><div className="font-medium">{r.title} {r.ai_generation_id && <AIBadge />}</div><div className="line-clamp-1 text-xs text-slate-500">{r.description}</div></Td>
              <Td className="text-xs">{label(r.category)}</Td>
              <Td className="text-xs">{label(r.criticality)}</Td>
              <Td className="text-xs">{r.gxp_impact ? "Yes" : "No"}</Td>
              <Td><RiskLevel level={r.risk_level} /></Td>
              <Td className="whitespace-nowrap text-[11px] text-slate-600">{r.link_counts?.risk_item ?? 0} risk · {r.link_counts?.test_case ?? 0} test</Td>
              <Td><Badge>{r.status}</Badge></Td>
            </tr>
          ))}
        </Table>
      )}
      <RequirementForm open={creating} projectId={projectId} onClose={() => setCreating(false)} onSaved={reload} />
      {selected && <RequirementDetail id={selected} onClose={() => setSelected(null)} onChange={reload} />}
    </Card>
  );
}

function RequirementForm({ open, projectId, onClose, onSaved, existing }: { open: boolean; projectId: string; onClose: () => void; onSaved: () => void; existing?: any }) {
  const { users } = useDirectory();
  const init = existing ?? { spec_type: "URS", category: "functional", criticality: "medium", gxp_impact: true, title: "", description: "" };
  const [f, setF] = useState<any>(init);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setF(existing ?? init), [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value || null });
  async function save() {
    setError(null);
    try {
      const body = { title: f.title, description: f.description, category: f.category, criticality: f.criticality, gxp_impact: f.gxp_impact, risk_level: f.risk_level || null, acceptance_criteria: f.acceptance_criteria, regulatory_reference: f.regulatory_reference, owner_id: f.owner_id || null };
      if (existing) await api.patch(`/requirements/${existing.id}`, { ...body, expected_version: existing.version, change_reason: reason || null });
      else await api.post("/requirements", { ...body, project_id: projectId, spec_type: f.spec_type });
      onSaved();
      onClose();
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <Dialog open={open} onClose={onClose} title={existing ? `Edit ${existing.req_code}` : "New requirement"} wide>
      <div className="grid grid-cols-3 gap-3">
        <div className="col-span-3"><ErrorNote error={error} /></div>
        {existing?.status === "approved" && <div className="col-span-3 rounded-md border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">This requirement is approved. Saving creates a new version (v{existing.version + 1}) in draft that must be re-approved. The approved version is preserved in history.</div>}
        {!existing && <Field label="Specification"><Select value={f.spec_type} onChange={set("spec_type")} options={SPEC_TYPES} /></Field>}
        <Field label="Category"><Select value={f.category} onChange={set("category")} options={REQ_CATEGORIES} /></Field>
        <Field label="Criticality"><Select value={f.criticality} onChange={set("criticality")} options={CRITICALITY} /></Field>
        <Field label="Title *" className="col-span-3"><Input value={f.title ?? ""} onChange={set("title")} /></Field>
        <Field label="Requirement statement *" className="col-span-3"><Textarea rows={3} value={f.description ?? ""} onChange={set("description")} placeholder="The system shall…" /></Field>
        <Field label="Acceptance criteria" className="col-span-3"><Textarea rows={2} value={f.acceptance_criteria ?? ""} onChange={set("acceptance_criteria")} /></Field>
        <Field label="Risk level"><Select value={f.risk_level ?? ""} onChange={set("risk_level")} placeholder="Not assessed" options={LEVELS} /></Field>
        <Field label="Regulatory reference"><Input value={f.regulatory_reference ?? ""} onChange={set("regulatory_reference")} placeholder="e.g. 21 CFR 11.10(e)" /></Field>
        <Field label="Owner"><Select value={f.owner_id ?? ""} onChange={set("owner_id")} placeholder="—" options={users.map((u) => ({ value: u.id, label: u.full_name }))} /></Field>
        <label className="col-span-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.gxp_impact} onChange={set("gxp_impact")} /> GxP impact (drives conditional QA approval)</label>
        {existing?.status === "approved" && <Field label="Reason for change *" className="col-span-3"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>}
        <div className="col-span-3 flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.title || !f.description}>Save</Button></div>
      </div>
    </Dialog>
  );
}

function RequirementDetail({ id, onClose, onChange }: { id: string; onClose: () => void; onChange: () => void }) {
  const { can } = useMe();
  const { data, reload, error } = useApi<any>(`/requirements/${id}`);
  const [tab, setTab] = useState("details");
  const [editing, setEditing] = useState(false);
  const refresh = () => { reload(); onChange(); };
  async function obsolete() {
    const reason = prompt("Reason for making this requirement obsolete:");
    if (!reason) return;
    try { await api.post(`/requirements/${id}/obsolete`, { reason }); refresh(); } catch (e: any) { alert(e.message); }
  }
  return (
    <Dialog open onClose={onClose} title={data ? `${data.req_code} – ${data.title}` : "Requirement"} wide>
      <ErrorNote error={error} />
      {!data ? <Spinner /> : (
        <div className="space-y-4">
          <div className="flex items-center gap-2 text-xs">
            <Badge>{data.status}</Badge><span className="text-slate-500">v{data.version} · {data.spec_type}</span>{data.ai_generation_id && <AIBadge />}
            <div className="ml-auto flex gap-2">
              {can("requirement.write") && ["draft", "approved", "rejected"].includes(data.status) && <Button size="sm" variant="outline" onClick={() => setEditing(true)}>Edit</Button>}
              {can("requirement.write") && data.status !== "obsolete" && data.status !== "in_review" && <Button size="sm" variant="ghost" onClick={obsolete}>Make obsolete</Button>}
            </div>
          </div>
          <Tabs value={tab} onChange={setTab} tabs={[{ key: "details", label: "Details" }, { key: "trace", label: "Traceability" }, { key: "workflow", label: "Approval" }, { key: "signatures", label: "Signatures", count: data.signatures?.length }, { key: "history", label: "History", count: data.history?.length }]} />
          {tab === "details" && (
            <dl className="grid grid-cols-3 gap-3 text-sm">
              <div className="col-span-3"><dt className="text-xs text-slate-500">Requirement</dt><dd>{data.description}</dd></div>
              <div className="col-span-3"><dt className="text-xs text-slate-500">Acceptance criteria</dt><dd>{data.acceptance_criteria || "—"}</dd></div>
              <div><dt className="text-xs text-slate-500">Category</dt><dd>{label(data.category)}</dd></div>
              <div><dt className="text-xs text-slate-500">Criticality</dt><dd>{label(data.criticality)}</dd></div>
              <div><dt className="text-xs text-slate-500">Risk</dt><dd><RiskLevel level={data.risk_level} /></dd></div>
              <div><dt className="text-xs text-slate-500">GxP impact</dt><dd>{data.gxp_impact ? "Yes" : "No"}</dd></div>
              <div className="col-span-2"><dt className="text-xs text-slate-500">Regulatory reference</dt><dd>{data.regulatory_reference || "—"}</dd></div>
            </dl>
          )}
          {tab === "trace" && <TraceGraph trace={data.trace} />}
          {tab === "workflow" && <WorkflowPanel entityType="requirement" entityId={id} canSubmit={can("requirement.write") && data.status === "draft"} onChange={refresh} />}
          {tab === "signatures" && <SignatureList signatures={data.signatures} />}
          {tab === "history" && <VersionHistory history={data.history} />}
          <RequirementForm open={editing} projectId={data.project_id} existing={data} onClose={() => setEditing(false)} onSaved={refresh} />
        </div>
      )}
    </Dialog>
  );
}
