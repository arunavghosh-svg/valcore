"use client";
import Link from "next/link";
import { fmtDate, label } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { Badge, Card, CardHeader, PageHeader, Spinner, Table, Td } from "@/components/ui";
export default function Page() {
  const eq = useApi<any[]>("/systems?system_type=equipment");
  const projects = useApi<any[]>("/projects");
  const cqv = (projects.data ?? []).filter((p) => ["cqv", "equipment_qualification"].includes(p.validation_strategy));
  return (
    <div className="space-y-4">
      <PageHeader title="CQV / equipment qualification" subtitle="Equipment assets and qualification projects." />
      <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
        <b>Partially available.</b> Equipment is managed in the system inventory, and CQV projects use the standard lifecycle (requirements, risk, IQ/OQ/PQ test cases and executions, deviations, documents, traceability).
        A dedicated CQV workspace – commissioning checklists, calibration/maintenance integration, temperature-mapping data capture and qualification status dashboards – is <b>not yet implemented</b> (roadmap Phase 4).
      </div>
      <Card>
        <CardHeader title="CQV projects" />
        {!projects.data ? <Spinner /> : <Table head={["Project", "Strategy", "Phase", "Progress"]} empty={!cqv.length}>
          {cqv.map((p) => <tr key={p.id}><Td><Link className="text-brand-700 hover:underline" href={`/projects/${p.id}`}>{p.project_code} {p.name}</Link></Td><Td className="text-xs">{label(p.validation_strategy)}</Td><Td><Badge tone="in_progress">{p.lifecycle_status}</Badge></Td><Td className="text-xs">{p.progress?.completion_pct}%</Td></tr>)}
        </Table>}
      </Card>
      <Card>
        <CardHeader title="Equipment assets" />
        {!eq.data ? <Spinner /> : <Table head={["Asset", "Tag", "Manufacturer", "Qualification status", "Calibration due"]} empty={!eq.data.length}>
          {eq.data.map((s) => <tr key={s.id}><Td><Link className="text-brand-700 hover:underline" href={`/systems/${s.id}`}>{s.system_code} {s.name}</Link></Td><Td className="text-xs">{s.asset_tag ?? "—"}</Td><Td className="text-xs">{s.manufacturer}</Td><Td><Badge>{s.validation_status}</Badge></Td><Td className="text-xs">{fmtDate(s.calibration_due)}</Td></tr>)}
        </Table>}
      </Card>
    </div>
  );
}
