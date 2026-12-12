"use client";
import Link from "next/link";
import { use, useState } from "react";
import { Plus } from "lucide-react";
import { api, fmtDate, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { useDirectory, VersionHistory } from "@/components/gxp";
import { SystemForm } from "@/components/modules/systems";
import { AuditTable } from "@/components/modules/audit";
import { Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Tabs, Td } from "@/components/ui";

export default function SystemPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useMe();
  const { name } = useDirectory();
  const { data: s, error, reload } = useApi<any>(`/systems/${id}`);
  const history = useApi<any[]>(`/systems/${id}/history`);
  const [tab, setTab] = useState("profile");
  const [editing, setEditing] = useState(false);
  const [linking, setLinking] = useState(false);
  if (error) return <ErrorNote error={error} />;
  if (!s) return <Spinner />;
  const F = ({ k, v }: { k: string; v: any }) => <div><dt className="text-xs text-slate-500">{k}</dt><dd className="text-sm">{v ?? "—"}</dd></div>;
  return (
    <div className="space-y-4">
      <PageHeader crumbs={<Link href="/systems" className="hover:underline">System inventory</Link>} title={<>{s.name} <span className="text-base font-normal text-slate-400">{s.system_code}</span></>}
        subtitle={<span className="flex items-center gap-2">{label(s.system_type)} · GAMP {s.gamp_category} · <Badge>{s.validation_status}</Badge></span>}
        actions={can("system.write") && <Button variant="outline" onClick={() => setEditing(true)}>Edit</Button>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "profile", label: "Profile" }, { key: "rel", label: "Relationships", count: s.relationships.length }, { key: "val", label: "Validation", count: s.projects.length + s.assessments.length }, { key: "history", label: "Versions", count: history.data?.length }, { key: "audit", label: "Audit trail" }]} />
      {tab === "profile" && (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2"><CardHeader title="System profile" /><CardBody><dl className="grid grid-cols-2 gap-3 md:grid-cols-3">
            <div className="col-span-full"><F k="Intended use" v={s.intended_use} /></div>
            <F k="Manufacturer" v={s.manufacturer} /><F k="Supplier" v={s.supplier} /><F k="Software version" v={s.software_version} />
            <F k="Hosting" v={label(s.hosting_model)} /><F k="Business process" v={s.business_process} /><F k="Department" v={s.department} />
            <F k="System owner" v={name(s.system_owner_id)} /><F k="Process owner" v={name(s.process_owner_id)} /><F k="Asset tag" v={s.asset_tag} />
            <div className="col-span-full"><F k="Infrastructure dependencies" v={s.infrastructure_dependencies} /></div>
          </dl></CardBody></Card>
          <Card><CardHeader title="GxP classification" description="Updated automatically when a GxP assessment is approved." /><CardBody><dl className="grid grid-cols-2 gap-3">
            <F k="GxP relevant" v={label(s.gxp_relevant)} /><F k="Impact" v={label(s.impact_type)} />
            <F k="Patient safety" v={label(s.patient_safety_impact)} /><F k="Product quality" v={label(s.product_quality_impact)} />
            <F k="Data integrity" v={label(s.data_integrity_impact)} /><F k="Criticality" v={label(s.criticality)} />
            <F k="Electronic records" v={s.has_electronic_records ? "Yes" : "No"} /><F k="Electronic signatures" v={s.has_electronic_signatures ? "Yes" : "No"} />
            <F k="Last validated" v={fmtDate(s.last_validated_on)} /><F k="Next periodic review" v={fmtDate(s.next_periodic_review)} />
            {s.calibration_due && <F k="Calibration due" v={fmtDate(s.calibration_due)} />}
          </dl></CardBody></Card>
        </div>
      )}
      {tab === "rel" && (
        <Card><CardHeader title="Interfaces & dependencies" actions={can("system.write") && <Button size="sm" onClick={() => setLinking(true)}><Plus size={13} /> Add relationship</Button>} />
          <Table head={["Direction", "Relationship", "System", "Data flow"]} empty={!s.relationships.length}>
            {s.relationships.map((r: any) => <tr key={r.id}><Td className="text-xs">{r.direction}</Td><Td className="text-xs">{label(r.relationship_type)}</Td><Td><Link className="text-brand-700 hover:underline" href={`/systems/${r.other?.id}`}>{r.other?.system_code} {r.other?.name}</Link></Td><Td className="text-xs">{r.data_flow ?? "—"}</Td></tr>)}
          </Table>
        </Card>
      )}
      {tab === "val" && (
        <div className="space-y-4">
          <Card><CardHeader title="Validation projects" /><Table head={["Project", "Strategy", "Phase"]} empty={!s.projects.length}>{s.projects.map((p: any) => <tr key={p.id}><Td><Link className="text-brand-700 hover:underline" href={`/projects/${p.id}`}>{p.project_code} {p.name}</Link></Td><Td className="text-xs">{label(p.validation_strategy)}</Td><Td><Badge tone="in_progress">{p.lifecycle_status}</Badge></Td></tr>)}</Table></Card>
          <Card><CardHeader title="GxP assessments" /><Table head={["Assessment", "Result", "Status"]} empty={!s.assessments.length}>{s.assessments.map((a: any) => <tr key={a.id}><Td><Link className="text-brand-700 hover:underline" href={`/assessments/${a.id}`}>{a.assessment_code} {a.title}</Link></Td><Td className="text-xs">{a.result?.criticality ? `${label(a.result.criticality)} criticality · ${label(a.result.impact_type)}` : "not evaluated"}</Td><Td><Badge>{a.status}</Badge></Td></tr>)}</Table></Card>
        </div>
      )}
      {tab === "history" && <Card><CardBody><VersionHistory history={history.data ?? []} /></CardBody></Card>}
      {tab === "audit" && <AuditTable entityType="gxp_systems" entityId={id} />}
      <SystemForm open={editing} existing={s} onClose={() => setEditing(false)} onSaved={() => { reload(); history.reload(); }} />
      {linking && <RelDialog id={id} onClose={() => setLinking(false)} onSaved={reload} />}
    </div>
  );
}

function RelDialog({ id, onClose, onSaved }: { id: string; onClose: () => void; onSaved: () => void }) {
  const systems = useApi<any[]>("/systems");
  const [f, setF] = useState({ target_id: "", relationship_type: "interfaces_with", data_flow: "" });
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try { await api.post(`/systems/${id}/relationships`, { ...f, data_flow: f.data_flow || null }); onSaved(); onClose(); } catch (e: any) { setError(e.message); }
  }
  return (
    <Dialog open onClose={onClose} title="Add relationship">
      <div className="space-y-3">
        <ErrorNote error={error} />
        <Field label="Relationship"><Select value={f.relationship_type} onChange={(e) => setF({ ...f, relationship_type: e.target.value })} options={["interfaces_with", "depends_on", "hosted_on", "part_of", "controls"]} /></Field>
        <Field label="Target system"><Select value={f.target_id} onChange={(e) => setF({ ...f, target_id: e.target.value })} placeholder="Select…" options={(systems.data ?? []).filter((s) => s.id !== id).map((s) => ({ value: s.id, label: `${s.system_code} – ${s.name}` }))} /></Field>
        <Field label="Data flow"><Input value={f.data_flow} onChange={(e) => setF({ ...f, data_flow: e.target.value })} placeholder="e.g. Batch status LIMS → ERP" /></Field>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.target_id}>Save</Button></div>
      </div>
    </Dialog>
  );
}
