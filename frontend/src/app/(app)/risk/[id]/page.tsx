"use client";
import Link from "next/link";
import { use, useState } from "react";
import { Plus, ShieldCheck } from "lucide-react";
import { api, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { SignatureList, useDirectory, WorkflowPanel } from "@/components/gxp";
import { previewScore } from "@/components/modules/risk";
import { AIBadge, Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, Input, PageHeader, RiskLevel, Select, Spinner, Table, Td, Textarea } from "@/components/ui";

export default function RiskAssessmentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useMe();
  const { name } = useDirectory();
  const { data: ra, error, reload } = useApi<any>(`/risk-assessments/${id}`);
  const [editing, setEditing] = useState<any>(null);
  const [accepting, setAccepting] = useState<any>(null);
  if (error) return <ErrorNote error={error} />;
  if (!ra) return <Spinner />;
  const meth = ra.methodology_snapshot;
  const draft = ra.status === "draft";
  return (
    <div className="space-y-4">
      <PageHeader crumbs={<Link href="/risk" className="hover:underline">Risk management</Link>} title={<>{ra.title} <span className="text-base font-normal text-slate-400">{ra.assessment_code}</span></>} subtitle={<>{label(ra.assessment_type)} · {meth.name} (v{meth.method_version}) · <Badge>{ra.status}</Badge></>}
        actions={can("risk.write") && draft && <Button onClick={() => setEditing({})}><Plus size={14} /> Add risk item</Button>} />
      <Card>
        <CardHeader title="Scoring methodology" description={`Acceptance threshold: residual level ≤ ${meth.acceptance_rule?.max_acceptable_level ?? "low"} is acceptable without formal acceptance.`} />
        <CardBody className="flex flex-wrap gap-6 text-xs">
          {meth.dimensions.map((d: any) => <div key={d.key}><div className="font-medium">{d.label} ({d.key})</div>{d.scale.map((s: any) => <div key={s.value} className="text-slate-600">{s.value} – {s.label}</div>)}</div>)}
          {meth.levels?.length > 0 && <div><div className="font-medium">Levels ({meth.method_type})</div>{meth.levels.map((l: any) => <div key={l.level}><RiskLevel level={l.level} /> <span className="text-slate-500">{l.min}–{l.max}</span></div>)}</div>}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Risk items" description={draft ? "Items can be edited while the assessment is in draft." : "The assessment is locked; a new assessment is needed for changes."} />
        <Table head={["ID", "Hazard / failure mode", "Cause → effect", "Initial", "Controls", "Residual", "Acceptance", "Links", ""]} empty={!ra.items.length}>
          {ra.items.map((i: any) => (
            <tr key={i.id}>
              <Td className="font-mono text-xs">{i.risk_code}</Td>
              <Td><div className="font-medium">{i.hazard} {i.ai_generation_id && <AIBadge />}</div><div className="text-xs text-slate-500">{i.process_step}</div></Td>
              <Td className="max-w-[220px] text-xs">{i.cause} → {i.effect}</Td>
              <Td><RiskLevel level={i.initial_level} score={i.initial_score} /><div className="text-[10px] text-slate-500">{JSON.stringify(i.initial_scores).replace(/[{}"]/g, "")}</div></Td>
              <Td className="max-w-[220px] text-xs">{i.controls}{i.control_type && <div className="text-slate-500">{label(i.control_type)}</div>}</Td>
              <Td><RiskLevel level={i.residual_level} score={i.residual_score} /></Td>
              <Td>{i.acceptance_status === "open" && i.acceptable ? <Badge tone="approved" className="whitespace-nowrap">within threshold</Badge> : <Badge>{i.acceptance_status}</Badge>}{i.accepted_by && <div className="text-[10px] text-slate-500">{name(i.accepted_by)}</div>}</Td>
              <Td className="text-[11px] text-slate-600">{i.links.length}</Td>
              <Td className="whitespace-nowrap">
                {draft && can("risk.write") && <Button size="sm" variant="ghost" onClick={() => setEditing(i)}>Edit</Button>}
                {can("risk.accept") && ["open", "mitigation_required"].includes(i.acceptance_status) && !i.acceptable && <Button size="sm" variant="outline" onClick={() => setAccepting(i)}><ShieldCheck size={12} /> Decide</Button>}
              </Td>
            </tr>
          ))}
        </Table>
      </Card>
      <WorkflowPanel entityType="risk_assessment" entityId={id} canSubmit={can("risk.write") && draft} onChange={reload} />
      <Card><CardHeader title="Electronic signatures" /><CardBody><SignatureList signatures={ra.signatures} /></CardBody></Card>
      {editing && <ItemDialog ra={ra} item={editing} onClose={() => setEditing(null)} onSaved={reload} />}
      {accepting && <AcceptDialog item={accepting} onClose={() => setAccepting(null)} onSaved={reload} />}
    </div>
  );
}

function ItemDialog({ ra, item, onClose, onSaved }: { ra: any; item: any; onClose: () => void; onSaved: () => void }) {
  const meth = ra.methodology_snapshot;
  const reqs = useApi<any[]>(ra.project_id && !item.id ? `/requirements?project_id=${ra.project_id}` : null);
  const [f, setF] = useState<any>({ initial_scores: {}, residual_scores: {}, requirement_ids: [], ...item });
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value || null });
  const setScore = (which: string, k: string, v: string) => setF({ ...f, [which]: { ...f[which], [k]: v ? Number(v) : undefined } });
  const pi = previewScore(meth, f.initial_scores);
  const pr = previewScore(meth, f.residual_scores);
  async function save() {
    setError(null);
    const body = { process_step: f.process_step, hazard: f.hazard, effect: f.effect, cause: f.cause, controls: f.controls, control_type: f.control_type, initial_scores: f.initial_scores, residual_scores: f.residual_scores };
    try {
      if (item.id) await api.patch(`/risk-items/${item.id}`, { ...body, expected_version: item.version });
      else await api.post(`/risk-assessments/${ra.id}/items`, { ...body, requirement_ids: f.requirement_ids });
      onSaved();
      onClose();
    } catch (e: any) {
      setError(e.message);
    }
  }
  const scoreRow = (which: string) => (
    <div className="flex gap-2">{meth.dimensions.map((d: any) => (
      <Field key={d.key} label={d.label} className="flex-1"><Select value={f[which]?.[d.key] ?? ""} onChange={(e) => setScore(which, d.key, e.target.value)} placeholder="—" options={d.scale.map((s: any) => ({ value: String(s.value), label: `${s.value} – ${s.label}` }))} /></Field>
    ))}</div>
  );
  return (
    <Dialog open onClose={onClose} title={item.id ? `Edit ${item.risk_code}` : "New risk item"} wide>
      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2"><ErrorNote error={error} /></div>
        <Field label="Process step / function"><Input value={f.process_step ?? ""} onChange={set("process_step")} /></Field>
        <Field label="Hazard / failure mode *"><Input value={f.hazard ?? ""} onChange={set("hazard")} /></Field>
        <Field label="Cause"><Textarea rows={2} value={f.cause ?? ""} onChange={set("cause")} /></Field>
        <Field label="Effect"><Textarea rows={2} value={f.effect ?? ""} onChange={set("effect")} /></Field>
        <div className="col-span-2 rounded-md border border-slate-200 p-3">
          <div className="mb-2 flex justify-between text-xs font-medium">Initial risk <span>Preview: <RiskLevel level={pi.level} score={pi.score} /></span></div>
          {scoreRow("initial_scores")}
        </div>
        <Field label="Controls / mitigations" className="col-span-2"><Textarea rows={2} value={f.controls ?? ""} onChange={set("controls")} /></Field>
        <Field label="Control type"><Select value={f.control_type ?? ""} onChange={set("control_type")} placeholder="—" options={["technical", "procedural", "testing", "design"]} /></Field>
        <div />
        <div className="col-span-2 rounded-md border border-slate-200 p-3">
          <div className="mb-2 flex justify-between text-xs font-medium">Residual risk (after controls) <span>Preview: <RiskLevel level={pr.level} score={pr.score} /></span></div>
          {scoreRow("residual_scores")}
        </div>
        {!item.id && reqs.data && (
          <Field label="Related requirements" className="col-span-2">
            <select multiple className="h-24 w-full rounded-md border border-slate-300 p-1 text-sm" value={f.requirement_ids} onChange={(e) => setF({ ...f, requirement_ids: Array.from(e.target.selectedOptions).map((o) => o.value) })}>
              {reqs.data.map((r) => <option key={r.id} value={r.id}>{r.req_code} – {r.title}</option>)}
            </select>
          </Field>
        )}
        <p className="col-span-2 text-[11px] text-slate-500">Scores and levels are computed by the server from the methodology snapshot; the preview is informational.</p>
        <div className="col-span-2 flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.hazard}>Save</Button></div>
      </div>
    </Dialog>
  );
}

function AcceptDialog({ item, onClose, onSaved }: { item: any; onClose: () => void; onSaved: () => void }) {
  const { me } = useMe();
  const [f, setF] = useState({ decision: "accepted", rationale: "", password: "", totp_code: "" });
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try {
      await api.post(`/risk-items/${item.id}/acceptance`, { ...f, totp_code: f.totp_code || null });
      onSaved();
      onClose();
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <Dialog open onClose={onClose} title={`Risk acceptance – ${item.risk_code}`}>
      <div className="space-y-3">
        <ErrorNote error={error} />
        <div className="rounded bg-slate-50 p-2 text-xs">{item.hazard} · residual <RiskLevel level={item.residual_level ?? item.initial_level} /></div>
        <Field label="Decision"><Select value={f.decision} onChange={(e) => setF({ ...f, decision: e.target.value })} options={[{ value: "accepted", label: "Accept residual risk" }, { value: "rejected", label: "Reject – further mitigation required" }]} /></Field>
        <Field label="Rationale *"><Textarea rows={3} value={f.rationale} onChange={(e) => setF({ ...f, rationale: e.target.value })} /></Field>
        <Field label="Password (re-authentication)"><Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
        {me?.user.mfa_enabled && <Field label="Authenticator code"><Input value={f.totp_code} onChange={(e) => setF({ ...f, totp_code: e.target.value })} /></Field>}
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.rationale || !f.password}>Record decision</Button></div>
      </div>
    </Dialog>
  );
}
