"use client";
import Link from "next/link";
import { useState } from "react";
import { Download, Link2 } from "lucide-react";
import { api, download, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, Progress, Select, Spinner, Table, Td } from "@/components/ui";

const GAP_TEXT: Record<string, string> = {
  orphaned_requirements: "Requirements with no risk or test link",
  untested_critical_requirements: "High-criticality / GxP requirements without a test",
  requirements_without_passed_test: "Requirements without a reviewed passing execution",
  unresolved_risks: "Risks above the acceptance threshold and not accepted",
  risks_without_verification: "Risks without a verifying test",
  tests_without_requirement: "Tests not linked to any requirement",
  failed_executions_without_deviation: "Failed executions with no linked deviation",
  open_deviations: "Open deviations",
};

export function TraceModule({ projectId }: { projectId: string }) {
  const { can } = useMe();
  const { data, error, reload } = useApi<any>(`/trace/matrix?project_id=${projectId}`);
  const [linking, setLinking] = useState(false);
  if (error) return <ErrorNote error={error} />;
  if (!data) return <Spinner />;
  const s = data.summary;
  const gaps = Object.entries(data.gaps as Record<string, any[]>);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Card className="p-3"><div className="text-xs text-slate-500">Requirements</div><div className="text-xl font-semibold">{s.requirements}</div></Card>
        <Card className="p-3"><div className="text-xs text-slate-500">Test coverage</div><Progress value={s.test_coverage_pct} /></Card>
        <Card className="p-3"><div className="text-xs text-slate-500">Verified (reviewed pass)</div><Progress value={s.verification_pct} /></Card>
        <Card className="p-3"><div className="text-xs text-slate-500">Risks / tests</div><div className="text-xl font-semibold">{s.risks} / {s.test_cases}</div></Card>
        <Card className="p-3"><div className="text-xs text-slate-500">Open gaps</div><div className={`text-xl font-semibold ${s.gap_count ? "text-red-700" : "text-emerald-700"}`}>{s.gap_count}</div></Card>
      </div>
      <Card>
        <CardHeader title="Traceability matrix" description={`Requirement → risk → test → execution → deviation. Generated ${new Date(data.generated_at).toISOString().slice(0, 16)} UTC from live links.`} actions={<>
          {can("trace.write") && <Button size="sm" variant="outline" onClick={() => setLinking(true)}><Link2 size={13} /> Add link</Button>}
          <Button size="sm" variant="outline" onClick={() => download(`/trace/matrix.xlsx?project_id=${projectId}`)}><Download size={13} /> Export XLSX</Button>
        </>} />
        <Table head={["Requirement", "Risks", "Tests & latest result", "Deviations", "Verified"]} empty={!data.rows.length}>
          {data.rows.map((r: any) => (
            <tr key={r.requirement.id}>
              <Td><Link href={`/requirements?project=${projectId}&open=${r.requirement.id}`} className="font-mono text-xs text-brand-700 hover:underline">{r.requirement.code}</Link><div className="text-xs">{r.requirement.title}</div></Td>
              <Td className="text-xs">{r.risks.map((k: any) => <div key={k.id}>{k.code} <span className="text-slate-500">{k.hazard} ({k.residual_level ?? k.initial_level ?? "unscored"})</span></div>)}{!r.risks.length && <span className="text-slate-400">—</span>}</Td>
              <Td className="text-xs">{r.tests.map((t: any) => <div key={t.id} className="flex items-center gap-1"><Link href={`/tests/${t.id}`} className="hover:underline">{t.code}</Link>{t.latest_result ? <Badge>{t.latest_result}</Badge> : <span className="text-slate-400">not run</span>}{t.latest_status && <span className="text-[10px] text-slate-500">{label(t.latest_status)}</span>}</div>)}{!r.tests.length && <span className="text-red-600">no test</span>}</Td>
              <Td className="text-xs">{r.deviations.map((d: any) => <div key={d.id}>{d.code} <Badge>{d.status}</Badge></div>)}{!r.deviations.length && <span className="text-slate-400">—</span>}</Td>
              <Td>{r.verified ? <Badge tone="approved">verified</Badge> : <Badge tone="pending">open</Badge>}</Td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card>
        <CardHeader title="Gap analysis" description="Computed automatically from the trace graph and record statuses." />
        <CardBody className="grid gap-3 md:grid-cols-2">
          {gaps.map(([k, items]) => (
            <div key={k} className={`rounded-md border p-3 ${items.length ? "border-amber-200 bg-amber-50/40" : "border-slate-200"}`}>
              <div className="flex items-center justify-between text-sm"><span className="font-medium">{GAP_TEXT[k] ?? label(k)}</span><span className={`tabular-nums ${items.length ? "text-amber-800" : "text-emerald-700"}`}>{items.length}</span></div>
              {items.slice(0, 6).map((g: any) => <div key={g.id} className="mt-1 text-xs text-slate-600">{g.code} – {g.title}{g.severity ? ` (${g.severity})` : ""}</div>)}
              {items.length > 6 && <div className="mt-1 text-xs text-slate-500">+{items.length - 6} more</div>}
            </div>
          ))}
        </CardBody>
      </Card>
      {linking && <LinkDialog projectId={projectId} onClose={() => setLinking(false)} onSaved={reload} />}
    </div>
  );
}

function LinkDialog({ projectId, onClose, onSaved }: { projectId: string; onClose: () => void; onSaved: () => void }) {
  const reqs = useApi<any[]>(`/requirements?project_id=${projectId}`);
  const tests = useApi<any[]>(`/test-cases?project_id=${projectId}`);
  const risks = useApi<any[]>(`/risk-register?project_id=${projectId}`);
  const [src, setSrc] = useState("");
  const [tgt, setTgt] = useState("");
  const [error, setError] = useState<string | null>(null);
  const reqOpts = (reqs.data ?? []).map((r) => ({ value: `requirement:${r.id}`, label: `${r.req_code} – ${r.title}` }));
  const tgtOpts = [
    ...(tests.data ?? []).map((t) => ({ value: `test_case:${t.id}`, label: `Test ${t.test_code} – ${t.title}` })),
    ...(risks.data ?? []).map((r) => ({ value: `risk_item:${r.id}`, label: `Risk ${r.risk_code} – ${r.hazard}` })),
  ];
  async function save() {
    const [st, sid] = src.split(":");
    const [tt, tid] = tgt.split(":");
    try {
      await api.post("/trace/links", { source_type: st, source_id: sid, target_type: tt, target_id: tid });
      onSaved();
      onClose();
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <Dialog open onClose={onClose} title="Create trace link">
      <div className="space-y-3">
        <ErrorNote error={error} />
        <Field label="Requirement"><Select value={src} onChange={(e) => setSrc(e.target.value)} placeholder="Select…" options={reqOpts} /></Field>
        <Field label="Linked to (test case or risk)"><Select value={tgt} onChange={(e) => setTgt(e.target.value)} placeholder="Select…" options={tgtOpts} /></Field>
        <p className="text-[11px] text-slate-500">Allowed link directions are enforced by the traceability engine; links are audit-trailed and removal requires a reason.</p>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!src || !tgt}>Create link</Button></div>
      </div>
    </Dialog>
  );
}
