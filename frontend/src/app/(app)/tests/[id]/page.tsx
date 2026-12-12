"use client";
import Link from "next/link";
import { use, useState } from "react";
import { Play } from "lucide-react";
import { api, fmtDateTime, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { SignatureList, useDirectory, VersionHistory, WorkflowPanel } from "@/components/gxp";
import { TestCaseForm } from "@/components/modules/tests";
import { AIBadge, Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, Input, PageHeader, RiskLevel, Spinner, Table, Tabs, Td } from "@/components/ui";

export default function TestCasePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useMe();
  const { name } = useDirectory();
  const { data: t, error, reload } = useApi<any>(`/test-cases/${id}`);
  const [tab, setTab] = useState("steps");
  const [editing, setEditing] = useState(false);
  const [starting, setStarting] = useState(false);
  if (error) return <ErrorNote error={error} />;
  if (!t) return <Spinner />;
  return (
    <div className="space-y-4">
      <PageHeader crumbs={<Link href="/tests" className="hover:underline">Test management</Link>} title={<>{t.title} <span className="text-base font-normal text-slate-400">{t.test_code}</span></>}
        subtitle={<span className="flex items-center gap-2">{t.test_type} · {label(t.approach)} · v{t.version} · <Badge>{t.status}</Badge> <RiskLevel level={t.risk_level} /> {t.ai_generation_id && <AIBadge />}</span>}
        actions={<>
          {can("test.write") && ["draft", "approved", "rejected"].includes(t.status) && <Button variant="outline" onClick={() => setEditing(true)}>Edit</Button>}
          {can("test.execute") && t.status === "approved" && <Button onClick={() => setStarting(true)}><Play size={14} /> Start execution</Button>}
        </>} />
      {t.status !== "approved" && <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-xs text-slate-600">Formal execution is only possible once the test case is approved.</div>}
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "steps", label: "Script" }, { key: "runs", label: "Executions", count: t.executions.length }, { key: "workflow", label: "Approval" }, { key: "sig", label: "Signatures", count: t.signatures.length }, { key: "history", label: "History", count: t.history.length }]} />
      {tab === "steps" && (
        <Card>
          <CardBody className="space-y-3 text-sm">
            <div><span className="text-xs text-slate-500">Objective</span><div>{t.objective}</div></div>
            <div><span className="text-xs text-slate-500">Preconditions</span><div>{t.preconditions || "—"}</div></div>
            <div><span className="text-xs text-slate-500">Acceptance criteria</span><div>{t.acceptance_criteria || "—"}</div></div>
            <div><span className="text-xs text-slate-500">Linked records</span><div className="text-xs">{Object.entries(t.links.reduce((acc: Record<string, number>, l: any) => { const k = label(l.source_id === id ? l.target_type : l.source_type); acc[k] = (acc[k] ?? 0) + 1; return acc; }, {})).map(([k, v]) => `${k} ×${v}`).join(", ") || "none"}</div></div>
          </CardBody>
          <Table head={["#", "Instruction", "Expected result"]} empty={!t.steps.length}>
            {t.steps.map((s: any) => <tr key={s.n}><Td>{s.n}</Td><Td>{s.instruction}</Td><Td>{s.expected}</Td></tr>)}
          </Table>
        </Card>
      )}
      {tab === "runs" && (
        <Card>
          <Table head={["Run", "TC version", "Environment", "Tester", "Started", "Result", "Status"]} empty={!t.executions.length}>
            {t.executions.map((e: any) => (
              <tr key={e.id}><Td><Link className="text-brand-700 hover:underline" href={`/executions/${e.id}`}>#{e.run_number}</Link></Td><Td>v{e.test_case_version}</Td><Td className="text-xs">{e.environment}</Td><Td className="text-xs">{name(e.executed_by)}</Td><Td className="text-xs">{fmtDateTime(e.started_at)}</Td><Td>{e.result ? <Badge>{e.result}</Badge> : "—"}</Td><Td><Badge>{e.status}</Badge></Td></tr>
            ))}
          </Table>
        </Card>
      )}
      {tab === "workflow" && <WorkflowPanel entityType="test_case" entityId={id} canSubmit={can("test.write") && t.status === "draft"} onChange={reload} />}
      {tab === "sig" && <Card><CardBody><SignatureList signatures={t.signatures} /></CardBody></Card>}
      {tab === "history" && <Card><CardBody><VersionHistory history={t.history} /></CardBody></Card>}
      <TestCaseForm open={editing} projectId={t.project_id} existing={t} onClose={() => setEditing(false)} onSaved={reload} />
      {starting && <StartDialog id={id} onClose={() => setStarting(false)} />}
    </div>
  );
}

function StartDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const [env, setEnv] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function start() {
    try {
      const ex = await api.post(`/test-cases/${id}/executions`, { environment: env || null });
      window.location.href = `/executions/${ex.id}`;
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <Dialog open onClose={onClose} title="Start formal execution">
      <div className="space-y-3">
        <ErrorNote error={error} />
        <Field label="Test environment" hint="e.g. LIMS-VAL, equipment asset tag"><Input value={env} onChange={(e) => setEnv(e.target.value)} /></Field>
        <p className="text-[11px] text-slate-500">Results are recorded contemporaneously and attributed to you. Recorded step results cannot be edited.</p>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={start}>Start</Button></div>
      </div>
    </Dialog>
  );
}
