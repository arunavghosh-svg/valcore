"use client";
// Domain components shared across modules: e-signature dialog, workflow panel,
// signature manifestation, project selector, user names, trace drill-down.
import Link from "next/link";
import { useState } from "react";
import { PenLine, Send, XCircle } from "lucide-react";
import { api, fmtDateTime, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, Input, Select, Table, Td, Textarea } from "@/components/ui";

export function useDirectory() {
  const { data } = useApi<any[]>("/users/directory");
  const byId = Object.fromEntries((data ?? []).map((u) => [u.id, u]));
  return { users: data ?? [], name: (id?: string | null) => (id ? byId[id]?.full_name ?? "Unknown user" : "—") };
}

export function ProjectSelect({ value, onChange, allowAll }: { value: string; onChange: (v: string) => void; allowAll?: boolean }) {
  const { data } = useApi<any[]>("/projects");
  return (
    <Select
      className="w-80"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={allowAll ? "All projects" : "Select a project…"}
      options={(data ?? []).map((p) => ({ value: p.id, label: `${p.project_code} – ${p.name}` }))}
    />
  );
}

/** Electronic signature: re-authentication + meaning + optional comment (21 CFR 11.50/11.200-style). */
export function SignDialog({ task, onClose, onDone }: { task: any | null; onClose: () => void; onDone: (inst: any) => void }) {
  const { me } = useMe();
  const [decision, setDecision] = useState("approved");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!task) return null;
  async function sign() {
    setBusy(true);
    setError(null);
    try {
      const inst = await api.post(`/workflows/tasks/${task.id}/sign`, { decision, password, totp_code: totp || null, comment: comment || null });
      setPassword("");
      onDone(inst);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open onClose={onClose} title="Electronic signature">
      <div className="space-y-3">
        <div className="rounded-md bg-slate-50 p-3 text-xs text-slate-700">
          <div><span className="text-slate-500">Record:</span> {task.instance?.title ?? task.title ?? "—"}</div>
          <div><span className="text-slate-500">Step:</span> {task.step_name} · <span className="text-slate-500">Meaning:</span> <b>{label(task.meaning)}</b></div>
          <div><span className="text-slate-500">Signer:</span> {me?.user.full_name} ({me?.user.email})</div>
        </div>
        <ErrorNote error={error} />
        <Field label="Decision">
          <Select value={decision} onChange={(e) => setDecision(e.target.value)} options={[{ value: "approved", label: "Approve" }, { value: "rejected", label: "Reject (returns record for rework)" }]} />
        </Field>
        <Field label="Comment" hint={decision === "rejected" ? "A rejection reason is mandatory." : "Optional."}>
          <Textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} />
        </Field>
        <Field label="Re-enter your password to sign"><Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" /></Field>
        {me?.user.mfa_enabled && <Field label="Authenticator code"><Input value={totp} onChange={(e) => setTotp(e.target.value)} inputMode="numeric" /></Field>}
        <p className="text-[11px] text-slate-500">By signing you confirm that this electronic signature is the legally binding equivalent of your handwritten signature. The signature is bound to the record content hash at the time of signing.</p>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={sign} disabled={busy || !password} variant={decision === "rejected" ? "danger" : "default"}><PenLine size={14} /> {busy ? "Signing…" : "Sign"}</Button>
        </div>
      </div>
    </Dialog>
  );
}

export function SignatureList({ signatures }: { signatures?: any[] }) {
  if (!signatures?.length) return <p className="text-xs text-slate-500">No electronic signatures recorded.</p>;
  return (
    <Table head={["Signer", "Meaning", "Decision", "Signed (UTC)", "Version", "Comment"]}>
      {signatures.map((s) => (
        <tr key={s.id}>
          <Td><div className="font-medium">{s.signer_name}</div><div className="text-[11px] text-slate-500">{s.signer_email}</div></Td>
          <Td>{s.meaning_text || label(s.meaning)}</Td>
          <Td><Badge>{s.decision}</Badge></Td>
          <Td className="whitespace-nowrap text-xs">{fmtDateTime(s.signed_at)}</Td>
          <Td className="text-xs">{s.entity_version}</Td>
          <Td className="text-xs">{s.comment || "—"}<div className="font-mono text-[10px] text-slate-400" title="Record hash at signing">#{s.record_hash?.slice(0, 12)}</div></Td>
        </tr>
      ))}
    </Table>
  );
}

/** Shows workflow instances for a record, lets eligible users sign, and lets authors submit. */
export function WorkflowPanel({ entityType, entityId, canSubmit, onChange, submitLabel = "Submit for approval" }: { entityType: string; entityId: string; canSubmit?: boolean; onChange?: () => void; submitLabel?: string }) {
  const { me } = useMe();
  const { data, reload } = useApi<any[]>(`/workflows?entity_type=${entityType}&entity_id=${entityId}`);
  const { name } = useDirectory();
  const [task, setTask] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const active = data?.find((i) => i.status === "active");
  const refresh = () => {
    reload();
    onChange?.();
  };
  async function submit() {
    setError(null);
    try {
      await api.post("/workflows/submit", { entity_type: entityType, entity_id: entityId });
      refresh();
    } catch (e: any) {
      setError(e.message);
    }
  }
  async function cancel(id: string) {
    const reason = prompt("Reason for cancelling this workflow (recorded in the audit trail):");
    if (!reason) return;
    try {
      await api.post(`/workflows/${id}/cancel`, { reason });
      refresh();
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <Card>
      <CardHeader
        title="Review & approval workflow"
        description="Configured per tenant; steps, roles and signature meanings come from the workflow definition."
        actions={canSubmit && !active && <Button size="sm" onClick={submit}><Send size={13} /> {submitLabel}</Button>}
      />
      <CardBody className="space-y-4">
        <ErrorNote error={error} />
        {!data?.length && <p className="text-sm text-slate-500">No workflow has been started for this record.</p>}
        {data?.map((inst) => (
          <div key={inst.id} className="rounded-md border border-slate-200">
            <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50 px-3 py-2 text-xs">
              <div className="flex items-center gap-2">
                <Badge>{inst.status}</Badge>
                <span className="font-medium">{inst.definition_snapshot?.name}</span>
                <span className="text-slate-500">v{inst.definition_snapshot?.version} · record {inst.entity_version} · started {fmtDateTime(inst.created_at)} by {name(inst.started_by)}</span>
              </div>
              {inst.status === "active" && (me?.user.permissions.includes("workflow.manage") || inst.started_by === me?.user.id) && (
                <button className="flex items-center gap-1 text-red-600 hover:underline" onClick={() => cancel(inst.id)}><XCircle size={12} /> Cancel</button>
              )}
            </div>
            <ol className="divide-y divide-slate-100">
              {inst.tasks.map((t: any) => {
                const eligible = t.status === "pending" && t.allowed_roles.some((r: string) => me?.user.roles.includes(r)) && me?.user.permissions.includes("signature.sign");
                return (
                  <li key={t.id} className="flex items-center gap-3 px-3 py-2 text-sm">
                    <span className="w-6 text-center text-xs text-slate-400">{t.step_order}</span>
                    <div className="flex-1">
                      <div className="font-medium">{t.step_name} <span className="text-xs font-normal text-slate-500">· {label(t.meaning)}</span></div>
                      <div className="text-[11px] text-slate-500">Roles: {t.allowed_roles.map(label).join(", ")}{t.due_date && t.status === "pending" ? ` · due ${t.due_date}` : ""}</div>
                      {t.completed_by && <div className="text-[11px] text-slate-600">{label(t.status)} by {name(t.completed_by)} · {fmtDateTime(t.completed_at)}{t.comment ? ` – “${t.comment}”` : ""}</div>}
                    </div>
                    <Badge>{t.status}</Badge>
                    {eligible && <Button size="sm" onClick={() => setTask({ ...t, title: inst.title })}><PenLine size={13} /> Sign</Button>}
                  </li>
                );
              })}
            </ol>
          </div>
        ))}
      </CardBody>
      <SignDialog task={task} onClose={() => setTask(null)} onDone={() => { setTask(null); refresh(); }} />
    </Card>
  );
}

const ENTITY_ROUTE: Record<string, (id: string) => string> = {
  requirement: (id) => `/requirements?open=${id}`,
  test_case: (id) => `/tests/${id}`,
  test_execution: (id) => `/executions/${id}`,
  risk_item: () => `/risk`,
  deviation: () => `/deviations`,
};
export function entityHref(type: string, id: string) {
  return ENTITY_ROUTE[type]?.(id) ?? "#";
}

export function TraceGraph({ trace }: { trace?: { nodes: any[]; edges: any[]; root: string } }) {
  if (!trace?.nodes?.length) return <p className="text-xs text-slate-500">No trace links.</p>;
  const byDepth: Record<number, any[]> = {};
  trace.nodes.forEach((n) => (byDepth[n.depth] ??= []).push(n));
  return (
    <div className="flex gap-6 overflow-x-auto">
      {Object.keys(byDepth).sort().map((d) => (
        <div key={d} className="min-w-[180px] space-y-2">
          <div className="text-[10px] uppercase tracking-wide text-slate-400">{d === "0" ? "Record" : `Depth ${d}`}</div>
          {byDepth[+d].map((n) => (
            <Link key={n.type + n.id} href={entityHref(n.type, n.id)} className="block rounded border border-slate-200 bg-white px-2 py-1.5 text-xs hover:border-brand-500">
              <div className="text-[10px] uppercase text-slate-400">{label(n.type)}</div>
              <div className="font-medium">{n.label}</div>
              {n.status && <Badge className="mt-1">{n.status}</Badge>}
            </Link>
          ))}
        </div>
      ))}
    </div>
  );
}

export function VersionHistory({ history }: { history?: any[] }) {
  const { name } = useDirectory();
  if (!history?.length) return <p className="text-xs text-slate-500">No prior versions – changes to approved records create a versioned snapshot with a mandatory reason.</p>;
  return (
    <Table head={["Version", "Changed by", "When (UTC)", "Reason"]}>
      {history.map((h) => (
        <tr key={h.id}><Td>v{h.version}</Td><Td>{name(h.changed_by)}</Td><Td className="text-xs">{fmtDateTime(h.changed_at)}</Td><Td className="text-xs">{h.change_reason}</Td></tr>
      ))}
    </Table>
  );
}

export function NotImplemented({ title, phase, children, planned }: { title: string; phase: string; children?: React.ReactNode; planned: string[] }) {
  return (
    <div className="space-y-4">
      <div className="mb-5">
        <h1 className="text-xl font-semibold">{title}</h1>
        <p className="text-sm text-slate-500">Module status: <b>not yet implemented</b> – scheduled for roadmap {phase}.</p>
      </div>
      <Card>
        <CardBody className="space-y-3 text-sm">
          <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-amber-900">
            This module is intentionally not simulated. No records can be created here yet, and no placeholder data is shown as if it were real.
          </div>
          <div>
            <div className="mb-1 font-medium">Planned scope</div>
            <ul className="list-disc space-y-0.5 pl-5 text-slate-600">{planned.map((p) => <li key={p}>{p}</li>)}</ul>
          </div>
        </CardBody>
      </Card>
      {children}
    </div>
  );
}
