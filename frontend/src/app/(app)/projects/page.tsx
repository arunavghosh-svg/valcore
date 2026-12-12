"use client";
import Link from "next/link";
import { useState } from "react";
import { Plus } from "lucide-react";
import { api, fmtDate, label } from "@/lib/api";
import { STRATEGIES } from "@/lib/constants";
import { useApi, useMe } from "@/lib/hooks";
import { useDirectory } from "@/components/gxp";
import { Badge, Button, Card, Dialog, ErrorNote, Field, Input, PageHeader, Progress, Select, Spinner, Table, Td, Textarea } from "@/components/ui";

export default function Projects() {
  const { can } = useMe();
  const [q, setQ] = useState("");
  const { data, error, reload } = useApi<any[]>(`/projects${q ? `?q=${encodeURIComponent(q)}` : ""}`, []);
  const [open, setOpen] = useState(false);
  return (
    <div>
      <PageHeader title="Validation projects" subtitle="CSV, CSA, CQV and qualification projects with lifecycle phase gates." actions={can("project.write") && <Button onClick={() => setOpen(true)}><Plus size={14} /> New project</Button>} />
      <ErrorNote error={error} />
      <Card>
        <div className="border-b border-slate-100 p-3"><Input className="max-w-xs" placeholder="Search name or code…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        {!data ? <Spinner /> : (
          <Table head={["Code", "Project", "Strategy", "Phase", "Criticality", "Progress", "Target"]} empty={!data.length}>
            {data.map((p) => (
              <tr key={p.id} className="hover:bg-slate-50">
                <Td className="whitespace-nowrap font-mono text-xs">{p.project_code}</Td>
                <Td><Link href={`/projects/${p.id}`} className="font-medium text-brand-700 hover:underline">{p.name}</Link><div className="text-xs text-slate-500">{p.department}</div></Td>
                <Td className="text-xs">{label(p.validation_strategy)}</Td>
                <Td><Badge tone="in_progress">{p.lifecycle_status}</Badge></Td>
                <Td className="text-xs">{label(p.criticality)}</Td>
                <Td className="w-48"><Progress value={p.progress?.completion_pct ?? 0} /></Td>
                <Td className="whitespace-nowrap text-xs">{fmtDate(p.target_end_date)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <NewProject open={open} onClose={() => setOpen(false)} onCreated={reload} />
    </div>
  );
}

function NewProject({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const sites = useApi<any[]>(open ? "/sites" : null);
  const systems = useApi<any[]>(open ? "/systems" : null);
  const templates = useApi<any[]>(open ? "/project-templates" : null);
  const { users } = useDirectory();
  const [f, setF] = useState<any>({ name: "", validation_strategy: "csv_traditional", criticality: "high" });
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value || null });
  async function save() {
    try {
      await api.post("/projects", f);
      onCreated();
      onClose();
    } catch (e: any) {
      setError(e.message);
    }
  }
  const userOpts = users.map((u) => ({ value: u.id, label: u.full_name }));
  return (
    <Dialog open={open} onClose={onClose} title="New validation project" wide>
      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2"><ErrorNote error={error} /></div>
        <Field label="Project name *" className="col-span-2"><Input value={f.name} onChange={set("name")} /></Field>
        <Field label="Description" className="col-span-2"><Textarea rows={2} onChange={set("description")} /></Field>
        <Field label="Validation strategy"><Select value={f.validation_strategy} onChange={set("validation_strategy")} options={STRATEGIES} /></Field>
        <Field label="Project template" hint="Optional – defines expected deliverables"><Select onChange={set("template_id")} placeholder="None" options={(templates.data ?? []).map((t) => ({ value: t.id, label: t.name }))} /></Field>
        <Field label="Site"><Select onChange={set("site_id")} placeholder="—" options={(sites.data ?? []).map((s) => ({ value: s.id, label: `${s.code} – ${s.name}` }))} /></Field>
        <Field label="System / equipment"><Select onChange={set("system_id")} placeholder="—" options={(systems.data ?? []).map((s) => ({ value: s.id, label: `${s.system_code} – ${s.name}` }))} /></Field>
        <Field label="Criticality"><Select value={f.criticality} onChange={set("criticality")} options={["high", "medium", "low"]} /></Field>
        <Field label="Department"><Input onChange={set("department")} /></Field>
        <Field label="Project owner"><Select onChange={set("owner_id")} placeholder="—" options={userOpts} /></Field>
        <Field label="QA representative"><Select onChange={set("qa_rep_id")} placeholder="—" options={userOpts} /></Field>
        <Field label="Validation lead"><Select onChange={set("validation_lead_id")} placeholder="—" options={userOpts} /></Field>
        <Field label="GxP classification"><Input onChange={set("gxp_classification")} placeholder="e.g. GxP – direct impact" /></Field>
        <Field label="Start date"><Input type="date" onChange={set("start_date")} /></Field>
        <Field label="Target completion"><Input type="date" onChange={set("target_end_date")} /></Field>
        <div className="col-span-2 flex justify-end gap-2 pt-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.name}>Create project</Button></div>
      </div>
    </Dialog>
  );
}
