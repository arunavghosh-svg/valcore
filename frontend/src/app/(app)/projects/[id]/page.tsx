"use client";
import Link from "next/link";
import { use, useState } from "react";
import { ArrowRight } from "lucide-react";
import { api, fmtDate, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { useDirectory } from "@/components/gxp";
import { DocumentsModule } from "@/components/modules/documents";
import { RequirementsModule } from "@/components/modules/requirements";
import { RiskAssessmentsModule } from "@/components/modules/risk";
import { TestCasesModule } from "@/components/modules/tests";
import { TraceModule } from "@/components/modules/trace";
import { Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, PageHeader, Progress, Spinner, Table, Tabs, Td, Textarea } from "@/components/ui";

const PHASES = ["planning", "specification", "risk_assessment", "testing", "reporting", "released", "closed"];

export default function ProjectWorkspace({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data: p, error, reload } = useApi<any>(`/projects/${id}`);
  const [tab, setTab] = useState("overview");
  if (error) return <ErrorNote error={error} />;
  if (!p) return <Spinner />;
  return (
    <div className="space-y-4">
      <PageHeader crumbs={<Link href="/projects" className="hover:underline">Validation projects</Link>} title={<>{p.name} <span className="text-base font-normal text-slate-400">{p.project_code}</span></>} subtitle={`${label(p.validation_strategy)} · ${p.system ? `${p.system.system_code} ${p.system.name}` : "No system linked"}`} />
      <PhaseBar status={p.lifecycle_status} />
      <Tabs value={tab} onChange={setTab} tabs={[
        { key: "overview", label: "Overview" },
        { key: "requirements", label: "Requirements", count: p.progress?.requirements },
        { key: "risk", label: "Risk", count: p.risk_assessments?.length },
        { key: "tests", label: "Tests", count: p.progress?.test_cases },
        { key: "documents", label: "Documents", count: p.progress?.documents },
        { key: "trace", label: "Traceability" },
      ]} />
      {tab === "overview" && <Overview p={p} reload={reload} />}
      {tab === "requirements" && <RequirementsModule projectId={id} />}
      {tab === "risk" && <RiskAssessmentsModule projectId={id} systemId={p.system_id} />}
      {tab === "tests" && <TestCasesModule projectId={id} />}
      {tab === "documents" && <DocumentsModule projectId={id} />}
      {tab === "trace" && <TraceModule projectId={id} />}
    </div>
  );
}

function PhaseBar({ status }: { status: string }) {
  const idx = PHASES.indexOf(status);
  return (
    <div className="flex items-center gap-1 overflow-x-auto rounded-lg border border-slate-200 bg-white p-2">
      {PHASES.map((ph, i) => (
        <div key={ph} className={`flex-1 whitespace-nowrap rounded px-2 py-1 text-center text-xs ${i === idx ? "bg-brand-600 font-medium text-white" : i < idx ? "bg-brand-50 text-brand-700" : "text-slate-400"}`}>{label(ph)}</div>
      ))}
      {idx < 0 && <Badge className="ml-2">{status}</Badge>}
    </div>
  );
}

function Overview({ p, reload }: { p: any; reload: () => void }) {
  const { can } = useMe();
  const { name } = useDirectory();
  const [to, setTo] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function transition() {
    setError(null);
    try {
      await api.post(`/projects/${p.id}/transition`, { to_status: to, reason: reason || null });
      setTo(null);
      reload();
    } catch (e: any) {
      setError(e.message);
    }
  }
  const pr = p.progress ?? {};
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="lg:col-span-2">
        <CardHeader title="Project details" />
        <CardBody>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm md:grid-cols-3">
            <div className="col-span-full"><dt className="text-xs text-slate-500">Description</dt><dd>{p.description || "—"}</dd></div>
            <div><dt className="text-xs text-slate-500">Department</dt><dd>{p.department || "—"}</dd></div>
            <div><dt className="text-xs text-slate-500">Business process</dt><dd>{p.business_process || "—"}</dd></div>
            <div><dt className="text-xs text-slate-500">GxP classification</dt><dd>{p.gxp_classification || "—"}</dd></div>
            <div><dt className="text-xs text-slate-500">Criticality</dt><dd>{label(p.criticality)}</dd></div>
            <div><dt className="text-xs text-slate-500">Start</dt><dd>{fmtDate(p.start_date)}</dd></div>
            <div><dt className="text-xs text-slate-500">Target completion</dt><dd>{fmtDate(p.target_end_date)}</dd></div>
            <div><dt className="text-xs text-slate-500">Owner</dt><dd>{name(p.owner_id)}</dd></div>
            <div><dt className="text-xs text-slate-500">Validation lead</dt><dd>{name(p.validation_lead_id)}</dd></div>
            <div><dt className="text-xs text-slate-500">QA representative</dt><dd>{name(p.qa_rep_id)}</dd></div>
            {p.system && <div className="col-span-full"><dt className="text-xs text-slate-500">System</dt><dd><Link className="text-brand-700 hover:underline" href={`/systems/${p.system.id}`}>{p.system.system_code} {p.system.name}</Link> · GAMP {p.system.gamp_category} · <Badge>{p.system.validation_status}</Badge></dd></div>}
          </dl>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Progress" description="Computed from record statuses." />
        <CardBody className="space-y-3 text-sm">
          <Progress value={pr.completion_pct ?? 0} />
          <div className="flex justify-between"><span>Requirements approved</span><span className="tabular-nums">{pr.requirements_approved}/{pr.requirements}</span></div>
          <div className="flex justify-between"><span>Test executions reviewed</span><span className="tabular-nums">{pr.tests_reviewed}/{pr.test_cases}</span></div>
          <div className="flex justify-between"><span>Documents approved</span><span className="tabular-nums">{pr.documents_approved}/{pr.documents}</span></div>
          {can("project.write") && p.allowed_transitions?.length > 0 && (
            <div className="border-t border-slate-100 pt-3">
              <div className="mb-2 text-xs font-medium text-slate-600">Move lifecycle phase</div>
              <div className="flex flex-wrap gap-2">{p.allowed_transitions.map((t: string) => <Button key={t} size="sm" variant="outline" onClick={() => setTo(t)}><ArrowRight size={12} /> {label(t)}</Button>)}</div>
              <p className="mt-2 text-[11px] text-slate-500">Release requires an approved Validation Summary / Final Validation Report (phase gate enforced server-side).</p>
            </div>
          )}
        </CardBody>
      </Card>
      <Card className="lg:col-span-3">
        <CardHeader title="Active approval workflows" />
        <Table head={["Record", "Workflow", "Current step", "Due", "Status"]} empty={!p.active_workflows?.length}>
          {(p.active_workflows ?? []).map((w: any) => (
            <tr key={w.id}><Td>{w.title}</Td><Td className="text-xs">{w.definition_snapshot?.name}</Td><Td className="text-xs">Step {w.current_order}</Td><Td className="text-xs">{fmtDate(w.due_date)}</Td><Td><Badge>{w.status}</Badge></Td></tr>
          ))}
        </Table>
      </Card>
      <Dialog open={!!to} onClose={() => setTo(null)} title={`Move project to “${label(to)}”`}>
        <div className="space-y-3">
          <ErrorNote error={error} />
          <Field label="Reason / comment"><Textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          <div className="flex justify-end gap-2"><Button variant="outline" onClick={() => setTo(null)}>Cancel</Button><Button onClick={transition}>Confirm</Button></div>
        </div>
      </Dialog>
    </div>
  );
}
