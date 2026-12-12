"use client";
import Link from "next/link";
import { useState } from "react";
import { Plus } from "lucide-react";
import { api, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { useDirectory } from "@/components/gxp";
import { Badge, Button, Card, CardHeader, Dialog, ErrorNote, Field, Input, RISK_COLORS, Select, Spinner, Table, Td, Textarea } from "@/components/ui";

export const RA_TYPES = ["system_risk", "fmea", "functional", "dira"];

export function LevelCounts({ counts }: { counts?: Record<string, number> }) {
  if (!counts) return null;
  return (
    <div className="flex gap-2 text-[11px]">
      {Object.entries(counts).map(([k, v]) => (
        <span key={k} className="flex items-center gap-1" title={`${v} ${k}`}><span className="h-2 w-2 rounded-sm" style={{ background: RISK_COLORS[k] }} />{k[0].toUpperCase()}:{v}</span>
      ))}
    </div>
  );
}

export function RiskAssessmentsModule({ projectId, systemId, type }: { projectId?: string; systemId?: string; type?: string }) {
  const { can } = useMe();
  const { data, error, reload } = useApi<any[]>(`/risk-assessments${projectId ? `?project_id=${projectId}` : ""}`);
  const [creating, setCreating] = useState(false);
  const rows = (data ?? []).filter((r) => !type || r.assessment_type === type);
  return (
    <Card>
      <CardHeader title={type === "dira" ? "Data integrity risk assessments" : "Risk assessments"} description="Scored with the tenant's configured methodology (snapshotted at creation)." actions={can("risk.write") && <Button size="sm" onClick={() => setCreating(true)}><Plus size={13} /> New assessment</Button>} />
      <ErrorNote error={error} />
      {!data ? <Spinner /> : (
        <Table head={["Code", "Title", "Type", "Methodology", "Items", "Levels", "Status"]} empty={!rows.length}>
          {rows.map((r) => (
            <tr key={r.id} className="hover:bg-slate-50">
              <Td className="font-mono text-xs">{r.assessment_code}</Td>
              <Td><Link href={`/risk/${r.id}`} className="font-medium text-brand-700 hover:underline">{r.title}</Link></Td>
              <Td className="text-xs">{label(r.assessment_type)}</Td>
              <Td className="text-xs">{r.methodology_name}</Td>
              <Td className="text-xs">{r.item_count}</Td>
              <Td><LevelCounts counts={r.level_counts} /></Td>
              <Td><Badge>{r.status}</Badge></Td>
            </tr>
          ))}
        </Table>
      )}
      {creating && <NewRA projectId={projectId} systemId={systemId} type={type} onClose={() => setCreating(false)} onSaved={reload} />}
    </Card>
  );
}

function NewRA({ projectId, systemId, type, onClose, onSaved }: any) {
  const meths = useApi<any[]>("/config/risk-methodologies");
  const projects = useApi<any[]>("/projects");
  const systems = useApi<any[]>("/systems");
  const [f, setF] = useState<any>({ title: "", assessment_type: type ?? "system_risk", project_id: projectId ?? "", system_id: systemId ?? "", methodology_id: "" });
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  async function save() {
    try {
      const ra = await api.post("/risk-assessments", { ...f, project_id: f.project_id || null, system_id: f.system_id || null });
      onSaved();
      window.location.href = `/risk/${ra.id}`;
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <Dialog open onClose={onClose} title="New risk assessment">
      <div className="space-y-3">
        <ErrorNote error={error} />
        <Field label="Title *"><Input value={f.title} onChange={set("title")} /></Field>
        <Field label="Type"><Select value={f.assessment_type} onChange={set("assessment_type")} options={RA_TYPES} /></Field>
        <Field label="Methodology *"><Select value={f.methodology_id} onChange={set("methodology_id")} placeholder="Select…" options={(meths.data ?? []).map((m) => ({ value: m.id, label: m.name }))} /></Field>
        <Field label="Project"><Select value={f.project_id} onChange={set("project_id")} placeholder="—" options={(projects.data ?? []).map((p) => ({ value: p.id, label: `${p.project_code} – ${p.name}` }))} /></Field>
        <Field label="System"><Select value={f.system_id} onChange={set("system_id")} placeholder="—" options={(systems.data ?? []).map((s) => ({ value: s.id, label: `${s.system_code} – ${s.name}` }))} /></Field>
        <Field label="Scope"><Textarea rows={2} onChange={set("scope")} /></Field>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} disabled={!f.title || !f.methodology_id}>Create</Button></div>
      </div>
    </Dialog>
  );
}

/** Client-side preview only; the server computes the authoritative score and level. */
export function previewScore(meth: any, scores: Record<string, number>): { score: number | null; level: string | null } {
  const dims = meth?.dimensions ?? [];
  const vals = dims.map((d: any) => scores[d.key]);
  if (vals.some((v: any) => v == null || v === "")) return { score: null, level: null };
  if (meth.method_type === "matrix") {
    const lvl = meth.matrix?.[String(vals[0])]?.[String(vals[1])] ?? null;
    return { score: null, level: lvl };
  }
  const total = meth.method_type === "product" ? vals.reduce((a: number, b: number) => a * Number(b), 1) : vals.reduce((a: number, b: number) => a + Number(b), 0);
  const lv = (meth.levels ?? []).find((l: any) => total >= l.min && total <= l.max);
  return { score: total, level: lv?.level ?? null };
}

export function RiskRegister({ projectId }: { projectId?: string }) {
  const [level, setLevel] = useState("");
  const { name } = useDirectory();
  const { data } = useApi<any[]>(`/risk-register?${new URLSearchParams({ ...(projectId && { project_id: projectId }), ...(level && { level }) })}`);
  return (
    <Card>
      <CardHeader title="Risk register" description="All risk items across assessments in scope." actions={<Select className="w-36" value={level} onChange={(e) => setLevel(e.target.value)} placeholder="All levels" options={["low", "medium", "high", "critical"]} />} />
      {!data ? <Spinner /> : (
        <Table head={["Risk", "Hazard", "Assessment", "Initial", "Residual", "Owner", "Acceptance"]} empty={!data.length}>
          {data.map((r) => (
            <tr key={r.id}>
              <Td className="font-mono text-xs">{r.risk_code}</Td>
              <Td><div className="font-medium">{r.hazard}</div><div className="text-xs text-slate-500">{r.effect}</div></Td>
              <Td className="text-xs"><Link className="hover:underline" href={`/risk/${r.assessment_id}`}>{r.assessment_code}</Link></Td>
              <Td className="text-xs">{r.initial_level ?? "—"} ({r.initial_score ?? "–"})</Td>
              <Td className="text-xs">{r.residual_level ?? "—"} ({r.residual_score ?? "–"})</Td>
              <Td className="text-xs">{name(r.owner_id)}</Td>
              <Td><Badge tone={r.acceptance_status === "open" ? "pending" : undefined}>{r.acceptance_status}</Badge></Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}
