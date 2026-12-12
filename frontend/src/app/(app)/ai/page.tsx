"use client";
import Link from "next/link";
import { useState } from "react";
import { Bot, CheckCircle2, Search, ShieldAlert, Sparkles, XCircle } from "lucide-react";
import { api, fmtDateTime, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { ProjectSelect, useDirectory } from "@/components/gxp";
import { Badge, Button, Card, CardBody, CardHeader, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Tabs, Td, Textarea } from "@/components/ui";

const TASKS = [
  { key: "urs", label: "Draft URS", llm: true, desc: "Draft user requirements from a process description, grounded in controlled sources." },
  { key: "tests", label: "Draft test cases", llm: true, desc: "Propose test cases for approved requirements." },
  { key: "risks", label: "Recommend risks", llm: true, desc: "Suggest failure modes and controls for a draft risk assessment." },
  { key: "regulatory", label: "Regulatory Q&A", llm: true, desc: "Answer questions only from the controlled regulatory & SOP library, with citations." },
  { key: "consistency", label: "Document review", llm: true, desc: "Check a document for ambiguity, untestable statements and conflicts." },
  { key: "completeness", label: "Completeness check", llm: false, desc: "Rule-based validation package completeness check (no LLM)." },
];

export default function Copilot() {
  const { can } = useMe();
  const status = useApi<any>("/ai/status");
  const gens = useApi<any[]>("/ai/generations");
  const { name } = useDirectory();
  const [task, setTask] = useState("urs");
  const [tab, setTab] = useState("run");
  const s = status.data;
  return (
    <div className="space-y-4">
      <PageHeader title={<span className="flex items-center gap-2"><Sparkles size={20} className="text-violet-600" /> AI Validation Copilot</span>} subtitle="Governed assistance: AI drafts and checks – people decide. AI can never approve or sign GxP records." />
      {s && (
        <Card>
          <CardBody className="grid gap-4 md:grid-cols-3">
            <div>
              <div className="text-xs text-slate-500">LLM provider</div>
              {s.configured ? <div className="flex items-center gap-1.5 text-sm font-medium"><CheckCircle2 size={15} className="text-status-good" /> {s.provider} · {s.model}</div>
                : <div className="flex items-start gap-1.5 text-sm"><XCircle size={15} className="mt-0.5 shrink-0 text-status-critical" /><span><b>Not configured.</b> <span className="text-slate-600">{s.reason}</span> Rule-based tasks remain available.</span></div>}
            </div>
            <div className="md:col-span-2">
              <div className="text-xs text-slate-500">Governance controls</div>
              <ul className="mt-1 grid gap-x-4 text-xs text-slate-700 md:grid-cols-2">{s.governance.map((g: string) => <li key={g} className="flex gap-1"><ShieldAlert size={12} className="mt-0.5 shrink-0 text-violet-600" />{g}</li>)}</ul>
            </div>
          </CardBody>
        </Card>
      )}
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "run", label: "Assist" }, { key: "history", label: "Generations & review", count: gens.data?.filter((g) => g.status === "pending_review").length }, { key: "kb", label: "Knowledge base" }]} />
      {tab === "run" && (
        <div className="grid gap-4 lg:grid-cols-4">
          <div className="space-y-1">
            {TASKS.map((t) => (
              <button key={t.key} onClick={() => setTask(t.key)} className={`w-full rounded-md border px-3 py-2 text-left text-sm ${task === t.key ? "border-violet-500 bg-violet-50" : "border-slate-200 bg-white hover:border-slate-300"}`}>
                <div className="font-medium">{t.label} {!t.llm && <span className="text-[10px] text-slate-500">(rules)</span>}</div>
                <div className="text-[11px] text-slate-500">{t.desc}</div>
              </button>
            ))}
          </div>
          <div className="lg:col-span-3">{can("ai.use") && <TaskForm key={task} task={task} configured={!!s?.configured} onDone={() => gens.reload()} />}</div>
        </div>
      )}
      {tab === "history" && (
        <Card>
          {!gens.data ? <Spinner /> : (
            <Table head={["When (UTC)", "Task", "Engine / model", "Prompt", "Requested by", "Citations", "Status"]} empty={!gens.data.length}>
              {gens.data.map((g) => (
                <tr key={g.id} className="hover:bg-slate-50">
                  <Td className="whitespace-nowrap text-xs"><Link href={`/ai/${g.id}`} className="text-brand-700 hover:underline">{fmtDateTime(g.created_at)}</Link></Td>
                  <Td className="text-xs">{label(g.task)}</Td>
                  <Td className="text-xs">{g.engine} · {g.provider}/{g.model}</Td>
                  <Td className="text-xs">{g.prompt_key} v{g.prompt_version}</Td>
                  <Td className="text-xs">{name(g.requested_by)}</Td>
                  <Td className="text-xs">{g.citation_check?.passed === true ? "passed" : g.citation_check?.passed === false ? <span className="text-red-700">issues</span> : "—"}</Td>
                  <Td><Badge>{g.status}</Badge></Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      )}
      {tab === "kb" && <Knowledge />}
    </div>
  );
}

function TaskForm({ task, configured, onDone }: { task: string; configured: boolean; onDone: () => void }) {
  const t = TASKS.find((x) => x.key === task)!;
  const [project, setProject] = useState("");
  const [text, setText] = useState("");
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ras = useApi<any[]>(task === "risks" ? "/risk-assessments" : null);
  const docs = useApi<any[]>(task === "consistency" ? "/documents" : null);
  async function run() {
    setBusy(true);
    setError(null);
    try {
      const body: any = { urs: { project_id: project, description: text }, tests: { project_id: project }, risks: { risk_assessment_id: target }, regulatory: { question: text }, consistency: { document_id: target }, completeness: { project_id: project } }[task];
      const g = await api.post(`/ai/${task}`, body);
      onDone();
      window.location.href = `/ai/${g.id}`;
    } catch (e: any) {
      setError(e.message);
      onDone();
    } finally {
      setBusy(false);
    }
  }
  const needsProject = ["urs", "tests", "completeness"].includes(task);
  const ready = (!needsProject || project) && (!["urs", "regulatory"].includes(task) || text.length > 10) && (!["risks", "consistency"].includes(task) || target);
  return (
    <Card>
      <CardHeader title={t.label} description={t.desc} />
      <CardBody className="space-y-3">
        {t.llm && !configured && <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">No LLM provider is configured for this deployment. Running this task will be recorded as a failed generation and return an explicit error – no simulated output is produced.</div>}
        <ErrorNote error={error} />
        {needsProject && <Field label="Project"><ProjectSelect value={project} onChange={setProject} /></Field>}
        {task === "urs" && <Field label="Process / system description" hint="Describe the business process, intended use, data and users. Relevant controlled sources are retrieved automatically."><Textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} /></Field>}
        {task === "regulatory" && <Field label="Question"><Textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. What are the expectations for audit trail review?" /></Field>}
        {task === "risks" && <Field label="Draft risk assessment"><Select value={target} onChange={(e) => setTarget(e.target.value)} placeholder="Select…" options={(ras.data ?? []).filter((r) => r.status === "draft").map((r) => ({ value: r.id, label: `${r.assessment_code} – ${r.title}` }))} /></Field>}
        {task === "consistency" && <Field label="Document"><Select value={target} onChange={(e) => setTarget(e.target.value)} placeholder="Select…" options={(docs.data ?? []).map((d) => ({ value: d.id, label: `${d.doc_number} – ${d.title}` }))} /></Field>}
        <div className="flex items-center justify-between">
          <p className="text-[11px] text-slate-500">Output is stored with model, prompt version, sources and timestamp, and must be reviewed by a person before anything is created – always as a draft.</p>
          <Button onClick={run} disabled={busy || !ready} className="bg-violet-600 hover:bg-violet-700"><Bot size={14} /> {busy ? "Working…" : "Run"}</Button>
        </div>
      </CardBody>
    </Card>
  );
}

function Knowledge() {
  const { data } = useApi<any[]>("/ai/knowledge");
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any[] | null>(null);
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Search controlled sources" description="BM25 retrieval over approved, versioned knowledge documents (the only sources the copilot may cite)." />
        <CardBody className="space-y-3">
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); api.get(`/ai/knowledge/search?q=${encodeURIComponent(q)}`).then(setHits); }}>
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. audit trail review" /><Button><Search size={14} /> Search</Button>
          </form>
          {hits?.map((h: any) => (
            <div key={h.chunk_id} className="rounded border border-slate-200 p-2 text-xs">
              <div className="font-medium">{h.reference} – {h.title} <span className="font-normal text-slate-500">({h.authority}, {h.source_version}) score {h.score?.toFixed?.(2)}</span></div>
              <div className="mt-1 text-slate-700">{h.text}</div>
            </div>
          ))}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Knowledge library" description="Regulatory entries are paraphrased summaries for retrieval – not the official text. Approved tenant documents are indexed automatically." />
        <Table head={["Reference", "Title", "Type", "Authority", "Version", "Scope", "Status"]} empty={!data?.length}>
          {(data ?? []).map((k) => <tr key={k.id}><Td className="text-xs font-medium">{k.reference}</Td><Td className="text-xs">{k.title}</Td><Td className="text-xs">{label(k.source_type)}</Td><Td className="text-xs">{k.authority}</Td><Td className="text-xs">{k.source_version}</Td><Td className="text-xs">{k.scope}</Td><Td><Badge>{k.status}</Badge></Td></tr>)}
        </Table>
      </Card>
    </div>
  );
}
