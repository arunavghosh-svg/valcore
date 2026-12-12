"use client";
import Link from "next/link";
import { useState } from "react";
import { Plus } from "lucide-react";
import { api, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { Badge, Button, Card, Dialog, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Td } from "@/components/ui";

export default function Assessments() {
  const { can } = useMe();
  const { data, reload } = useApi<any[]>("/assessments");
  const [open, setOpen] = useState(false);
  return (
    <div>
      <PageHeader title="GxP assessment & classification" subtitle="Configurable questionnaire determining GxP relevance, impact, criticality, ER/ES applicability and the recommended validation approach." actions={can("assessment.write") && <Button onClick={() => setOpen(true)}><Plus size={14} /> New assessment</Button>} />
      <Card>
        {!data ? <Spinner /> : (
          <Table head={["Code", "Assessment", "System", "GxP", "Impact", "Criticality", "Score", "Status"]} empty={!data.length}>
            {data.map((a) => (
              <tr key={a.id} className="hover:bg-slate-50">
                <Td className="font-mono text-xs">{a.assessment_code}</Td>
                <Td><Link href={`/assessments/${a.id}`} className="font-medium text-brand-700 hover:underline">{a.title}</Link></Td>
                <Td className="text-xs">{a.system_name}</Td>
                <Td className="text-xs">{a.result?.gxp_relevant == null ? "—" : a.result.gxp_relevant ? "Yes" : "No"}</Td>
                <Td className="text-xs">{label(a.result?.impact_type)}</Td>
                <Td className="text-xs">{label(a.result?.criticality)}</Td>
                <Td className="text-xs tabular-nums">{a.result?.score ?? "—"}</Td>
                <Td><Badge>{a.status}</Badge></Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {open && <NewAssessment onClose={() => setOpen(false)} onSaved={reload} />}
    </div>
  );
}

function NewAssessment({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const systems = useApi<any[]>("/systems");
  const projects = useApi<any[]>("/projects");
  const [f, setF] = useState({ title: "", system_id: "", project_id: "" });
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try {
      const a = await api.post("/assessments", { ...f, project_id: f.project_id || null });
      onSaved();
      window.location.href = `/assessments/${a.id}`;
    } catch (e: any) { setError(e.message); }
  }
  return (
    <Dialog open onClose={onClose} title="New GxP assessment">
      <div className="space-y-3">
        <ErrorNote error={error} />
        <Field label="Title *"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="System *"><Select value={f.system_id} onChange={(e) => setF({ ...f, system_id: e.target.value })} placeholder="Select…" options={(systems.data ?? []).map((s) => ({ value: s.id, label: `${s.system_code} – ${s.name}` }))} /></Field>
        <Field label="Project"><Select value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })} placeholder="—" options={(projects.data ?? []).map((p) => ({ value: p.id, label: `${p.project_code} – ${p.name}` }))} /></Field>
        <p className="text-[11px] text-slate-500">The tenant&apos;s active assessment template is snapshotted into the assessment so later template changes don&apos;t alter it.</p>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.title || !f.system_id}>Create</Button></div>
      </div>
    </Dialog>
  );
}
