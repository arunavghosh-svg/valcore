"use client";
import Link from "next/link";
import { use, useState } from "react";
import { AlertTriangle, CheckCircle2, Paperclip, XCircle } from "lucide-react";
import { api, download, fmtDateTime, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { SignatureList, useDirectory, WorkflowPanel } from "@/components/gxp";
import { Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Td, Textarea } from "@/components/ui";

export default function ExecutionRunner({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { me, can } = useMe();
  const { name } = useDirectory();
  const { data: ex, error, reload } = useApi<any>(`/executions/${id}`);
  const [err, setErr] = useState<string | null>(null);
  const [devStep, setDevStep] = useState<any>(null);
  if (error) return <ErrorNote error={error} />;
  if (!ex) return <Spinner />;
  const mine = ex.executed_by === me?.user.id;
  const running = ex.status === "in_progress";

  async function complete() {
    setErr(null);
    try { await api.post(`/executions/${id}/complete`, { notes: null }); reload(); } catch (e: any) { setErr(e.message); }
  }
  async function voidRun() {
    const reason = prompt("Reason for voiding this execution:");
    if (!reason) return;
    try { await api.post(`/executions/${id}/void`, { reason }); reload(); } catch (e: any) { setErr(e.message); }
  }
  async function upload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("entity_type", "test_execution");
    fd.append("entity_id", id);
    fd.append("file", file);
    try { await api.post("/attachments", fd); reload(); } catch (e: any) { setErr(e.message); }
    e.target.value = "";
  }
  return (
    <div className="space-y-4">
      <PageHeader crumbs={<Link href={`/tests/${ex.test_case_id}`} className="hover:underline">{ex.test_case.test_code} {ex.test_case.title}</Link>} title={`Execution run #${ex.run_number}`}
        subtitle={<span className="flex items-center gap-2">Test case v{ex.test_case_version} · {ex.environment ?? "no environment"} · tester {name(ex.executed_by)} · started {fmtDateTime(ex.started_at)} <Badge>{ex.status}</Badge> {ex.result && <Badge>{ex.result}</Badge>}</span>}
        actions={<>
          {running && mine && <Button onClick={complete}>Complete execution</Button>}
          {["in_progress", "executed", "rejected"].includes(ex.status) && can("test.execute") && <Button variant="ghost" onClick={voidRun}>Void</Button>}
        </>} />
      <ErrorNote error={err} />
      {running && !mine && <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">Only the tester who started this execution can record results.</div>}
      <Card>
        <CardHeader title="Test steps" description={`Objective: ${ex.test_case.objective}`} />
        <Table head={["#", "Instruction", "Expected", "Actual result", "Outcome", "Recorded", ""]}>
          {ex.steps.map((s: any) => <StepRow key={s.id} s={s} eid={id} editable={running && mine && !s.outcome} onSaved={reload} onDeviation={() => setDevStep(s)} canDev={can("deviation.write") && s.outcome === "fail" && !s.deviation_id} />)}
        </Table>
      </Card>
      <Card>
        <CardHeader title="Objective evidence" description="Files are stored write-once with a SHA-256 checksum verified on download." actions={running && mine && <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-xs font-medium hover:bg-slate-50"><Paperclip size={13} /> Attach file<input type="file" className="hidden" onChange={upload} /></label>} />
        <Table head={["File", "Size", "SHA-256", "Uploaded"]} empty={!ex.attachments.length}>
          {ex.attachments.map((a: any) => (
            <tr key={a.id}><Td><button className="text-brand-700 hover:underline" onClick={() => download(`/attachments/${a.id}`)}>{a.filename}</button></Td><Td className="text-xs">{(a.size_bytes / 1024).toFixed(1)} KB</Td><Td className="font-mono text-[10px]">{a.sha256?.slice(0, 16)}…</Td><Td className="text-xs">{fmtDateTime(a.uploaded_at ?? a.created_at)}</Td></tr>
          ))}
        </Table>
      </Card>
      {["executed", "in_review", "reviewed", "rejected"].includes(ex.status) && <WorkflowPanel entityType="test_execution" entityId={id} canSubmit={ex.status === "executed" && (mine || can("test.review"))} submitLabel="Submit for review" onChange={reload} />}
      <Card><CardHeader title="Electronic signatures" /><CardBody><SignatureList signatures={ex.signatures} /></CardBody></Card>
      {devStep && <DeviationDialog eid={id} step={devStep} onClose={() => setDevStep(null)} onSaved={reload} />}
    </div>
  );
}

function StepRow({ s, eid, editable, onSaved, onDeviation, canDev }: any) {
  const [actual, setActual] = useState("");
  const [outcome, setOutcome] = useState("pass");
  const [err, setErr] = useState<string | null>(null);
  async function save() {
    setErr(null);
    try { await api.put(`/executions/${eid}/steps/${s.step_number}`, { actual_result: actual, outcome }); onSaved(); } catch (e: any) { setErr(e.message); }
  }
  return (
    <tr>
      <Td>{s.step_number}</Td>
      <Td className="max-w-[260px]">{s.instruction}</Td>
      <Td className="max-w-[220px] text-xs">{s.expected_result}</Td>
      <Td className="min-w-[220px]">{editable ? <Textarea rows={2} value={actual} onChange={(e) => setActual(e.target.value)} placeholder="Observed result" /> : <span className="text-xs">{s.actual_result ?? "—"}</span>}{err && <div className="text-xs text-red-600">{err}</div>}</Td>
      <Td>{editable ? <Select className="w-24" value={outcome} onChange={(e) => setOutcome(e.target.value)} options={["pass", "fail", "na"]} /> : s.outcome ? (
        <span className="inline-flex items-center gap-1 text-xs font-medium">{s.outcome === "pass" ? <CheckCircle2 size={13} className="text-status-good" /> : s.outcome === "fail" ? <XCircle size={13} className="text-status-critical" /> : null}{label(s.outcome)}</span>) : "—"}</Td>
      <Td className="whitespace-nowrap text-[11px] text-slate-500">{s.executed_at ? fmtDateTime(s.executed_at) : ""}{s.deviation_id && <div className="text-amber-700"><AlertTriangle size={11} className="inline" /> deviation linked</div>}</Td>
      <Td>{editable && <Button size="sm" onClick={save} disabled={!actual}>Record</Button>}{canDev && <Button size="sm" variant="outline" onClick={onDeviation}>Raise deviation</Button>}</Td>
    </tr>
  );
}

function DeviationDialog({ eid, step, onClose, onSaved }: any) {
  const [f, setF] = useState({ title: `Step ${step.step_number} failed`, description: `Expected: ${step.expected_result}\nActual: ${step.actual_result}`, severity: "minor" });
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try { await api.post(`/executions/${eid}/steps/${step.step_number}/deviation`, f); onSaved(); onClose(); } catch (e: any) { setError(e.message); }
  }
  return (
    <Dialog open onClose={onClose} title="Raise test deviation">
      <div className="space-y-3">
        <ErrorNote error={error} />
        <Field label="Title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Description"><Textarea rows={4} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <Field label="Severity"><Select value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value })} options={["minor", "major", "critical"]} /></Field>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save}>Raise deviation</Button></div>
      </div>
    </Dialog>
  );
}
