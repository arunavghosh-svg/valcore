"use client";
import Link from "next/link";
import { useState } from "react";
import { Plus } from "lucide-react";
import { api, fmtDate } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { AIBadge, Badge, Button, Card, CardHeader, Dialog, ErrorNote, Field, Input, Select, Spinner, Table, Td } from "@/components/ui";

export function DocumentsModule({ projectId }: { projectId?: string }) {
  const { can } = useMe();
  const [type, setType] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const types = useApi<any[]>("/config/document-types");
  const qs = new URLSearchParams({ ...(projectId && { project_id: projectId }), ...(type && { doc_type: type }), ...(status && { status }), ...(q && { q }) });
  const { data, error, reload } = useApi<any[]>(`/documents?${qs}`);
  const [creating, setCreating] = useState(false);
  return (
    <Card>
      <CardHeader title="Controlled documents" description="Template-driven, version-controlled deliverables with workflow approval and e-signatures." actions={can("document.write") && <Button size="sm" onClick={() => setCreating(true)}><Plus size={13} /> New document</Button>} />
      <div className="flex flex-wrap gap-2 border-b border-slate-100 p-3">
        <Input className="w-56" placeholder="Search number or title…" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select className="w-56" value={type} onChange={(e) => setType(e.target.value)} placeholder="All document types" options={(types.data ?? []).map((t) => ({ value: t.key, label: `${t.key} – ${t.name}` }))} />
        <Select className="w-40" value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All statuses" options={["draft", "in_review", "approved", "superseded", "obsolete"]} />
      </div>
      <ErrorNote error={error} />
      {!data ? <Spinner /> : (
        <Table head={["Number", "Title", "Type", "Current version", "Effective", "Status"]} empty={!data.length}>
          {data.map((d) => (
            <tr key={d.id} className="hover:bg-slate-50">
              <Td className="whitespace-nowrap font-mono text-xs">{d.doc_number}</Td>
              <Td><Link href={`/documents/${d.id}`} className="font-medium text-brand-700 hover:underline">{d.title}</Link> {d.current_version?.ai_generation_id && <AIBadge />}</Td>
              <Td className="text-xs">{d.doc_type_key}</Td>
              <Td className="text-xs">v{d.current_version?.label} <Badge className="ml-1">{d.current_version?.status}</Badge></Td>
              <Td className="text-xs">{d.effective_version_label ? `v${d.effective_version_label} · ${fmtDate(d.effective_date)}` : "—"}</Td>
              <Td><Badge>{d.status}</Badge></Td>
            </tr>
          ))}
        </Table>
      )}
      <NewDocument open={creating} projectId={projectId} types={types.data ?? []} onClose={() => setCreating(false)} onCreated={reload} />
    </Card>
  );
}

function NewDocument({ open, projectId, types, onClose, onCreated }: { open: boolean; projectId?: string; types: any[]; onClose: () => void; onCreated: () => void }) {
  const projects = useApi<any[]>(open ? "/projects" : null);
  const templates = useApi<any[]>(open ? "/config/document-templates" : null);
  const [f, setF] = useState<any>({ doc_type_key: "URS", title: "", project_id: projectId ?? "" });
  const [error, setError] = useState<string | null>(null);
  const tpl = (templates.data ?? []).filter((t) => t.doc_type_key === f.doc_type_key);
  async function save() {
    try {
      const d = await api.post("/documents", { ...f, project_id: f.project_id || null, template_id: f.template_id || null });
      onCreated();
      onClose();
      window.location.href = `/documents/${d.id}`;
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <Dialog open={open} onClose={onClose} title="New controlled document">
      <div className="space-y-3">
        <ErrorNote error={error} />
        <Field label="Document type"><Select value={f.doc_type_key} onChange={(e) => setF({ ...f, doc_type_key: e.target.value, template_id: "" })} options={types.map((t) => ({ value: t.key, label: `${t.key} – ${t.name}` }))} /></Field>
        <Field label="Template" hint="The active template for the type is used if none is chosen. Sections such as requirement tables are generated from live records."><Select value={f.template_id ?? ""} onChange={(e) => setF({ ...f, template_id: e.target.value })} placeholder="Default template" options={tpl.map((t) => ({ value: t.id, label: `${t.name} (v${t.template_version ?? 1})` }))} /></Field>
        <Field label="Title *"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Project"><Select value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })} placeholder="None" options={(projects.data ?? []).map((p) => ({ value: p.id, label: `${p.project_code} – ${p.name}` }))} /></Field>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.title}>Create draft v1.0</Button></div>
      </div>
    </Dialog>
  );
}
