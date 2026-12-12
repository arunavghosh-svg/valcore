"use client";
import { useState } from "react";
import { Plus } from "lucide-react";
import { api, fmtDateTime } from "@/lib/api";
import { SEVERITY } from "@/lib/constants";
import { useApi, useMe } from "@/lib/hooks";
import { ProjectSelect, useDirectory } from "@/components/gxp";
import { Badge, Button, Card, CardHeader, Dialog, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Td, Textarea } from "@/components/ui";

export default function Deviations() {
  const { can } = useMe();
  const { name } = useDirectory();
  const [project, setProject] = useState("");
  const [status, setStatus] = useState("");
  const { data, reload } = useApi<any[]>(`/deviations?${new URLSearchParams({ ...(project && { project_id: project }), ...(status && { status }) })}`);
  const [edit, setEdit] = useState<any>(null);
  return (
    <div className="space-y-4">
      <PageHeader title="Deviations & CAPA" subtitle="Validation deviations raised from test execution or manually." actions={<>
        <ProjectSelect value={project} onChange={setProject} allowAll />
        {can("deviation.write") && <Button onClick={() => setEdit({})}><Plus size={14} /> Raise deviation</Button>}
      </>} />
      <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
        <b>Partially implemented.</b> Raising, tracking, impact assessment and root-cause capture work today, and deviations link into the traceability matrix.
        Formal investigation workflow, closure approval, CAPA records, effectiveness checks and trending are <b>not yet implemented</b> (roadmap Phase 3) – deviations cannot be closed in this release.
      </div>
      <Card>
        <CardHeader title="Deviations" actions={<Select className="w-36" value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All statuses" options={["open", "under_investigation", "closed"]} />} />
        {!data ? <Spinner /> : (
          <Table head={["Code", "Title", "Severity", "Identified", "Impact assessment", "Root cause", "Status", ""]} empty={!data.length}>
            {data.map((d) => (
              <tr key={d.id}>
                <Td className="font-mono text-xs">{d.deviation_code}</Td>
                <Td><div className="font-medium">{d.title}</div><div className="line-clamp-2 whitespace-pre-line text-xs text-slate-500">{d.description}</div></Td>
                <Td><Badge>{d.severity}</Badge></Td>
                <Td className="text-xs">{fmtDateTime(d.identified_at)}<div className="text-slate-500">{name(d.identified_by)}</div></Td>
                <Td className="max-w-[200px] text-xs">{d.impact_assessment ?? "—"}</Td>
                <Td className="max-w-[200px] text-xs">{d.root_cause ?? "—"}</Td>
                <Td><Badge>{d.status}</Badge></Td>
                <Td>{can("deviation.write") && <Button size="sm" variant="ghost" onClick={() => setEdit(d)}>Update</Button>}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {edit && <DevDialog dev={edit} project={project} onClose={() => setEdit(null)} onSaved={reload} />}
    </div>
  );
}

function DevDialog({ dev, project, onClose, onSaved }: any) {
  const projects = useApi<any[]>("/projects");
  const [f, setF] = useState<any>({ severity: "minor", project_id: project, ...dev });
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  async function save() {
    try {
      if (dev.id) await api.patch(`/deviations/${dev.id}`, { impact_assessment: f.impact_assessment || null, root_cause: f.root_cause || null, severity: f.severity, expected_version: dev.version });
      else await api.post("/deviations", { title: f.title, description: f.description, severity: f.severity, project_id: f.project_id || null });
      onSaved(); onClose();
    } catch (e: any) { setError(e.message); }
  }
  return (
    <Dialog open onClose={onClose} title={dev.id ? `Update ${dev.deviation_code}` : "Raise deviation"}>
      <div className="space-y-3">
        <ErrorNote error={error} />
        {!dev.id && <>
          <Field label="Project"><Select value={f.project_id ?? ""} onChange={set("project_id")} placeholder="—" options={(projects.data ?? []).map((p) => ({ value: p.id, label: `${p.project_code} – ${p.name}` }))} /></Field>
          <Field label="Title *"><Input value={f.title ?? ""} onChange={set("title")} /></Field>
          <Field label="Description *"><Textarea rows={3} value={f.description ?? ""} onChange={set("description")} /></Field>
        </>}
        <Field label="Severity"><Select value={f.severity} onChange={set("severity")} options={SEVERITY} /></Field>
        {dev.id && <>
          <Field label="Impact assessment"><Textarea rows={3} value={f.impact_assessment ?? ""} onChange={set("impact_assessment")} /></Field>
          <Field label="Root cause"><Textarea rows={3} value={f.root_cause ?? ""} onChange={set("root_cause")} /></Field>
        </>}
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!dev.id && (!f.title || !f.description)}>Save</Button></div>
      </div>
    </Dialog>
  );
}
