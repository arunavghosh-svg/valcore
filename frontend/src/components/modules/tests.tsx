"use client";
import Link from "next/link";
import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api, label } from "@/lib/api";
import { LEVELS, TEST_APPROACHES, TEST_TYPES } from "@/lib/constants";
import { useApi, useMe } from "@/lib/hooks";
import { AIBadge, Badge, Button, Card, CardHeader, Dialog, ErrorNote, Field, Input, RiskLevel, Select, Spinner, Table, Td, Textarea } from "@/components/ui";

export function TestCasesModule({ projectId }: { projectId: string }) {
  const { can } = useMe();
  const [type, setType] = useState("");
  const { data, error, reload } = useApi<any[]>(`/test-cases?project_id=${projectId}${type ? `&test_type=${type}` : ""}`);
  const [creating, setCreating] = useState(false);
  return (
    <Card>
      <CardHeader title="Test cases" description="Scripted and unscripted (CSA) tests linked to requirements and risks." actions={can("test.write") && <Button size="sm" onClick={() => setCreating(true)}><Plus size={13} /> New test case</Button>} />
      <div className="border-b border-slate-100 p-3"><Select className="w-44" value={type} onChange={(e) => setType(e.target.value)} placeholder="All test types" options={TEST_TYPES} /></div>
      <ErrorNote error={error} />
      {!data ? <Spinner /> : (
        <Table head={["ID", "Title", "Type", "Approach", "Risk", "Reqs", "Status", "Latest execution"]} empty={!data.length}>
          {data.map((t) => (
            <tr key={t.id} className="hover:bg-slate-50">
              <Td className="font-mono text-xs">{t.test_code}</Td>
              <Td><Link href={`/tests/${t.id}`} className="font-medium text-brand-700 hover:underline">{t.title}</Link> {t.ai_generation_id && <AIBadge />}</Td>
              <Td className="text-xs">{t.test_type}</Td>
              <Td className="text-xs">{label(t.approach)}</Td>
              <Td><RiskLevel level={t.risk_level} /></Td>
              <Td className="text-xs">{t.requirement_count}</Td>
              <Td><Badge>{t.status}</Badge></Td>
              <Td>{t.latest_execution ? <Link href={`/executions/${t.latest_execution.id}`} className="flex gap-1"><Badge>{t.latest_execution.result ?? t.latest_execution.status}</Badge><Badge>{t.latest_execution.status}</Badge></Link> : <span className="text-xs text-slate-400">not executed</span>}</Td>
            </tr>
          ))}
        </Table>
      )}
      <TestCaseForm open={creating} projectId={projectId} onClose={() => setCreating(false)} onSaved={reload} />
    </Card>
  );
}

export function TestCaseForm({ open, projectId, onClose, onSaved, existing }: { open: boolean; projectId: string; onClose: () => void; onSaved: () => void; existing?: any }) {
  const reqs = useApi<any[]>(open && !existing ? `/requirements?project_id=${projectId}` : null);
  const [f, setF] = useState<any>(existing ?? { test_type: "OQ", approach: "scripted", title: "", objective: "", steps: [{ instruction: "", expected: "" }], requirement_ids: [] });
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value || null });
  const setStep = (i: number, k: string, v: string) => setF({ ...f, steps: f.steps.map((s: any, j: number) => (j === i ? { ...s, [k]: v } : s)) });
  async function save() {
    setError(null);
    const steps = f.steps.filter((s: any) => s.instruction).map((s: any) => ({ instruction: s.instruction, expected: s.expected }));
    try {
      if (existing) await api.patch(`/test-cases/${existing.id}`, { title: f.title, test_type: f.test_type, approach: f.approach, objective: f.objective, preconditions: f.preconditions, acceptance_criteria: f.acceptance_criteria, risk_level: f.risk_level || null, steps, expected_version: existing.version, change_reason: reason || null });
      else await api.post("/test-cases", { ...f, project_id: projectId, steps, risk_level: f.risk_level || null });
      onSaved();
      onClose();
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <Dialog open={open} onClose={onClose} title={existing ? `Edit ${existing.test_code}` : "New test case"} wide>
      <div className="grid grid-cols-3 gap-3">
        <div className="col-span-3"><ErrorNote error={error} /></div>
        {existing?.status === "approved" && <div className="col-span-3 rounded-md border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">Approved test case: saving creates version {existing.version + 1} in draft; prior executions remain bound to the version they executed.</div>}
        <Field label="Title *" className="col-span-3"><Input value={f.title} onChange={set("title")} /></Field>
        <Field label="Type"><Select value={f.test_type} onChange={set("test_type")} options={TEST_TYPES} /></Field>
        <Field label="Approach"><Select value={f.approach} onChange={set("approach")} options={TEST_APPROACHES} /></Field>
        <Field label="Risk level"><Select value={f.risk_level ?? ""} onChange={set("risk_level")} placeholder="—" options={LEVELS} /></Field>
        <Field label="Objective *" className="col-span-3"><Textarea rows={2} value={f.objective ?? ""} onChange={set("objective")} /></Field>
        <Field label="Preconditions" className="col-span-3"><Textarea rows={2} value={f.preconditions ?? ""} onChange={set("preconditions")} /></Field>
        <div className="col-span-3 space-y-2">
          <div className="text-xs font-medium text-slate-700">Steps</div>
          {f.steps.map((s: any, i: number) => (
            <div key={i} className="flex items-start gap-2">
              <span className="mt-2 w-5 text-xs text-slate-400">{i + 1}</span>
              <Textarea rows={1} placeholder="Instruction" value={s.instruction} onChange={(e) => setStep(i, "instruction", e.target.value)} />
              <Textarea rows={1} placeholder="Expected result" value={s.expected} onChange={(e) => setStep(i, "expected", e.target.value)} />
              <button className="mt-2 text-slate-400 hover:text-red-600" onClick={() => setF({ ...f, steps: f.steps.filter((_: any, j: number) => j !== i) })} aria-label="Remove step"><Trash2 size={14} /></button>
            </div>
          ))}
          <Button size="sm" variant="ghost" onClick={() => setF({ ...f, steps: [...f.steps, { instruction: "", expected: "" }] })}><Plus size={12} /> Add step</Button>
        </div>
        <Field label="Acceptance criteria" className="col-span-3"><Input value={f.acceptance_criteria ?? ""} onChange={set("acceptance_criteria")} /></Field>
        {!existing && (
          <Field label="Verifies requirements" className="col-span-3" hint="Ctrl/Cmd-click to select several">
            <select multiple className="h-28 w-full rounded-md border border-slate-300 p-1 text-sm" value={f.requirement_ids} onChange={(e) => setF({ ...f, requirement_ids: Array.from(e.target.selectedOptions).map((o) => o.value) })}>
              {(reqs.data ?? []).filter((r) => r.status !== "obsolete").map((r) => <option key={r.id} value={r.id}>{r.req_code} – {r.title}</option>)}
            </select>
          </Field>
        )}
        {existing?.status === "approved" && <Field label="Reason for change *" className="col-span-3"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>}
        <div className="col-span-3 flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.title || !f.objective}>Save</Button></div>
      </div>
    </Dialog>
  );
}
