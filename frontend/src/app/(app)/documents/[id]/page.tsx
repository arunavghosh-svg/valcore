"use client";
import Link from "next/link";
import { use, useEffect, useState } from "react";
import { Download, FilePlus2, Lock, Save } from "lucide-react";
import { api, download, fmtDate, fmtDateTime } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { SignatureList, useDirectory, WorkflowPanel } from "@/components/gxp";
import { Markdown } from "@/components/markdown";
import { AIBadge, Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, PageHeader, Spinner, Table, Tabs, Td, Textarea } from "@/components/ui";

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useMe();
  const { name } = useDirectory();
  const { data: doc, error, reload } = useApi<any>(`/documents/${id}`);
  const [tab, setTab] = useState("content");
  const [content, setContent] = useState("");
  const [editing, setEditing] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [revising, setRevising] = useState(false);
  const cur = doc?.versions?.find((v: any) => v.id === doc.current_version_id);
  useEffect(() => { if (cur) setContent(cur.content ?? ""); }, [cur?.id, cur?.content_hash]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <ErrorNote error={error} />;
  if (!doc || !cur) return <Spinner />;
  const isDraft = cur.status === "draft" && !cur.locked;

  async function saveDraft() {
    setMsg(null);
    try {
      await api.put(`/documents/${id}/draft`, { content, expected_version: doc.version });
      setEditing(false);
      setMsg("Draft saved.");
      reload();
    } catch (e: any) { setMsg(e.message); }
  }
  return (
    <div className="space-y-4">
      <PageHeader crumbs={<Link href="/documents" className="hover:underline">Documents</Link>} title={<>{doc.title}</>}
        subtitle={<span className="flex flex-wrap items-center gap-2"><span className="font-mono">{doc.doc_number}</span> · {doc.doc_type_key} · current v{cur.label} <Badge>{cur.status}</Badge>{cur.locked && <span className="inline-flex items-center gap-1 text-xs text-slate-500"><Lock size={11} /> locked</span>}{doc.effective_date && <span className="text-xs">effective {fmtDate(doc.effective_date)}</span>}{cur.ai_generation_id && <AIBadge />}</span>}
        actions={<>
          <Button variant="outline" size="sm" onClick={() => download(`/documents/${id}/versions/${cur.id}/export?fmt=pdf`)}><Download size={13} /> PDF</Button>
          <Button variant="outline" size="sm" onClick={() => download(`/documents/${id}/versions/${cur.id}/export?fmt=docx`)}><Download size={13} /> DOCX</Button>
          {can("document.write") && cur.status === "approved" && <Button size="sm" onClick={() => setRevising(true)}><FilePlus2 size={13} /> New revision</Button>}
        </>} />
      {msg && <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm">{msg}</div>}
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "content", label: "Content" }, { key: "workflow", label: "Approval" }, { key: "signatures", label: "Signatures", count: cur.signatures?.length }, { key: "versions", label: "Version history", count: doc.versions.length }]} />
      {tab === "content" && (
        <Card>
          <CardHeader title={`Version ${cur.label}`} description={isDraft ? "Draft – editable. Generated sections reflect live records at creation; regenerate by creating a revision." : "This version is locked. Approved content can never be modified – create a new revision instead."}
            actions={isDraft && can("document.write") && (editing ? <><Button size="sm" variant="outline" onClick={() => { setEditing(false); setContent(cur.content); }}>Cancel</Button><Button size="sm" onClick={saveDraft}><Save size={13} /> Save draft</Button></> : <Button size="sm" variant="outline" onClick={() => setEditing(true)}>Edit draft</Button>)} />
          <CardBody>
            {editing ? (
              <div className="grid gap-4 lg:grid-cols-2">
                <Textarea className="min-h-[560px] font-mono text-xs" value={content} onChange={(e) => setContent(e.target.value)} />
                <div className="max-h-[560px] overflow-auto rounded border border-slate-200 p-4"><Markdown source={content} /></div>
              </div>
            ) : (
              <div className="relative">
                {cur.status !== "approved" && <div className="pointer-events-none absolute right-0 top-0 rounded border border-red-300 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-red-500">{cur.status === "draft" ? "Draft – not for use" : "Uncontrolled – in review"}</div>}
                <Markdown source={cur.content ?? ""} />
              </div>
            )}
            <div className="mt-4 border-t border-slate-100 pt-2 font-mono text-[10px] text-slate-400">content sha256 {cur.content_hash}</div>
          </CardBody>
        </Card>
      )}
      {tab === "workflow" && <WorkflowPanel entityType="document_version" entityId={cur.id} canSubmit={can("document.write") && isDraft} onChange={reload} />}
      {tab === "signatures" && <Card><CardBody><SignatureList signatures={cur.signatures} /></CardBody></Card>}
      {tab === "versions" && (
        <Card>
          <Table head={["Version", "Status", "Change summary", "Created", "Approved", "Signatures", ""]}>
            {doc.versions.map((v: any) => (
              <tr key={v.id}>
                <Td>v{v.label}{v.locked && <Lock size={10} className="ml-1 inline text-slate-400" />}</Td>
                <Td><Badge>{v.status}</Badge></Td>
                <Td className="text-xs">{v.change_summary}</Td>
                <Td className="text-xs">{fmtDateTime(v.created_at)}<div className="text-slate-500">{name(v.created_by)}</div></Td>
                <Td className="text-xs">{fmtDateTime(v.approved_at)}</Td>
                <Td className="text-xs">{v.signatures?.length ?? 0}</Td>
                <Td><Button size="sm" variant="ghost" onClick={() => download(`/documents/${id}/versions/${v.id}/export?fmt=pdf`)}>PDF</Button></Td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
      {revising && <RevisionDialog id={id} onClose={() => setRevising(false)} onDone={() => { setRevising(false); reload(); }} />}
    </div>
  );
}

function RevisionDialog({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: () => void }) {
  const [summary, setSummary] = useState("");
  const [regen, setRegen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try { await api.post(`/documents/${id}/revisions`, { change_summary: summary, regenerate_from_template: regen }); onDone(); } catch (e: any) { setError(e.message); }
  }
  return (
    <Dialog open onClose={onClose} title="Create new major revision">
      <div className="space-y-3">
        <ErrorNote error={error} />
        <p className="text-xs text-slate-600">The approved version stays effective and unchanged until the new revision is approved; it is then superseded.</p>
        <Field label="Change summary *"><Textarea rows={3} value={summary} onChange={(e) => setSummary(e.target.value)} /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={regen} onChange={(e) => setRegen(e.target.checked)} /> Regenerate content from template and current records</label>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={summary.length < 5}>Create revision</Button></div>
      </div>
    </Dialog>
  );
}
