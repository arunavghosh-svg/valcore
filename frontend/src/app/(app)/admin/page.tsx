"use client";
import { useState } from "react";
import { Plus } from "lucide-react";
import { api, fmtDateTime, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { Badge, Button, Card, CardBody, CardHeader, Dialog, ErrorNote, Field, Input, PageHeader, Select, Spinner, Table, Tabs, Td, Textarea } from "@/components/ui";

export default function Admin() {
  const { can, me } = useMe();
  const tabs = [
    can("users.manage") && { key: "users", label: "Users" },
    can("roles.manage") && { key: "roles", label: "Roles & permissions" },
    { key: "workflows", label: "Workflows" },
    can("tenant.admin") && { key: "settings", label: "Organisation settings" },
    { key: "config", label: "Configuration" },
    { key: "modules", label: "Module status" },
    me?.user.is_super_admin && { key: "platform", label: "Platform tenants" },
  ].filter(Boolean) as { key: string; label: string }[];
  const [tab, setTab] = useState<string>("");
  const active = tab || tabs[0]?.key;
  return (
    <div className="space-y-4">
      <PageHeader title="Administration" subtitle={`${me?.tenant.name ?? ""} – configuration is tenant-specific and every change is audit-trailed.`} />
      <Tabs value={active} onChange={setTab} tabs={tabs} />
      {active === "users" && <Users />}
      {active === "roles" && <Roles />}
      {active === "workflows" && <Workflows />}
      {active === "settings" && <Settings />}
      {active === "config" && <Config />}
      {active === "modules" && <Modules />}
      {active === "platform" && <Platform />}
    </div>
  );
}

function Users() {
  const { data, reload } = useApi<any[]>("/admin/users");
  const roles = useApi<any[]>("/admin/roles");
  const sites = useApi<any[]>("/sites");
  const [edit, setEdit] = useState<any>(null);
  const siteName = (id: string | null) => (id ? sites.data?.find((s) => s.id === id)?.code ?? "site" : "all sites");
  return (
    <Card>
      <CardHeader title="Users" description="Accounts are unique and never shared. Deactivate instead of deleting to preserve attributability." actions={<Button size="sm" onClick={() => setEdit({ roles: [] })}><Plus size={13} /> New user</Button>} />
      {!data ? <Spinner /> : (
        <Table head={["Name", "Email", "Roles (scope)", "MFA", "Last login", "Status", ""]}>
          {data.map((u) => (
            <tr key={u.id}>
              <Td><div className="font-medium">{u.full_name}</div><div className="text-xs text-slate-500">{u.job_title}</div></Td>
              <Td className="text-xs">{u.email}</Td>
              <Td className="text-xs">{u.roles.map((r: any) => <div key={r.assignment_id}>{r.role_name} <span className="text-slate-500">({siteName(r.site_id)})</span></div>)}</Td>
              <Td className="text-xs">{u.mfa_enabled ? "Enabled" : "—"}</Td>
              <Td className="text-xs">{fmtDateTime(u.last_login_at)}</Td>
              <Td>{!u.is_active ? <Badge tone="obsolete">inactive</Badge> : u.locked_until && new Date(u.locked_until) > new Date() ? <Badge tone="failed">locked</Badge> : <Badge tone="approved">active</Badge>}</Td>
              <Td><Button size="sm" variant="ghost" onClick={() => setEdit(u)}>Edit</Button></Td>
            </tr>
          ))}
        </Table>
      )}
      {edit && <UserDialog user={edit} roles={roles.data ?? []} sites={sites.data ?? []} onClose={() => setEdit(null)} onSaved={reload} />}
    </Card>
  );
}

function UserDialog({ user, roles, sites, onClose, onSaved }: any) {
  const isNew = !user.id;
  const [f, setF] = useState<any>({ email: user.email ?? "", full_name: user.full_name ?? "", job_title: user.job_title ?? "", password: "", is_active: user.is_active ?? true, roles: user.roles.map((r: any) => ({ role_key: r.role_key, site_id: r.site_id })) });
  const [reset, setReset] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function save(extra: any = {}) {
    setError(null);
    try {
      if (isNew) await api.post("/admin/users", { email: f.email, full_name: f.full_name, job_title: f.job_title || null, password: f.password, roles: f.roles });
      else await api.patch(`/admin/users/${user.id}`, { full_name: f.full_name, job_title: f.job_title || null, is_active: f.is_active, roles: f.roles, reset_password: reset || null, ...extra });
      onSaved(); onClose();
    } catch (e: any) { setError(e.message); }
  }
  return (
    <Dialog open onClose={onClose} title={isNew ? "New user" : `Edit ${user.full_name}`} wide>
      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2"><ErrorNote error={error} /></div>
        <Field label="Full name"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field label="Email"><Input value={f.email} disabled={!isNew} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="Job title"><Input value={f.job_title} onChange={(e) => setF({ ...f, job_title: e.target.value })} /></Field>
        {isNew ? <Field label="Initial password" hint="Must meet the password policy (min. 12 chars, mixed case, digit, symbol)"><Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
          : <Field label="Reset password (optional)"><Input type="password" value={reset} onChange={(e) => setReset(e.target.value)} /></Field>}
        <div className="col-span-2 space-y-2">
          <div className="text-xs font-medium">Role assignments</div>
          {f.roles.map((r: any, i: number) => (
            <div key={i} className="flex gap-2">
              <Select value={r.role_key} onChange={(e) => setF({ ...f, roles: f.roles.map((x: any, j: number) => (j === i ? { ...x, role_key: e.target.value } : x)) })} options={roles.map((x: any) => ({ value: x.key, label: x.name }))} />
              <Select value={r.site_id ?? ""} onChange={(e) => setF({ ...f, roles: f.roles.map((x: any, j: number) => (j === i ? { ...x, site_id: e.target.value || null } : x)) })} placeholder="All sites" options={sites.map((s: any) => ({ value: s.id, label: `${s.code} only` }))} />
              <Button variant="ghost" size="sm" onClick={() => setF({ ...f, roles: f.roles.filter((_: any, j: number) => j !== i) })}>Remove</Button>
            </div>
          ))}
          <Button size="sm" variant="outline" onClick={() => setF({ ...f, roles: [...f.roles, { role_key: roles[0]?.key, site_id: null }] })}><Plus size={12} /> Add role</Button>
        </div>
        {!isNew && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /> Active</label>}
        <div className="col-span-2 flex justify-end gap-2">
          {!isNew && user.locked_until && <Button variant="outline" onClick={() => save({ unlock: true })}>Unlock account</Button>}
          <Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => save()}>Save</Button>
        </div>
      </div>
    </Dialog>
  );
}

function Roles() {
  const { data, reload } = useApi<any[]>("/admin/roles");
  const perms = useApi<any[]>("/admin/permissions");
  const [edit, setEdit] = useState<any>(null);
  return (
    <Card>
      <CardHeader title="Roles" description="System roles are provided as defaults; permissions are configurable per organisation." actions={<Button size="sm" onClick={() => setEdit({ key: "", name: "", permissions: [] })}><Plus size={13} /> Custom role</Button>} />
      {!data ? <Spinner /> : (
        <Table head={["Role", "Permissions", ""]}>
          {data.map((r) => (
            <tr key={r.id}><Td><div className="font-medium">{r.name}</div><div className="text-xs text-slate-500">{r.key}{r.is_system ? " · default" : ""}</div></Td><Td className="text-[11px] text-slate-600">{r.permissions.join(", ")}</Td><Td><Button size="sm" variant="ghost" onClick={() => setEdit(r)}>Edit</Button></Td></tr>
          ))}
        </Table>
      )}
      {edit && <RoleDialog role={edit} perms={perms.data ?? []} onClose={() => setEdit(null)} onSaved={reload} />}
    </Card>
  );
}

function RoleDialog({ role, perms, onClose, onSaved }: any) {
  const [f, setF] = useState({ ...role });
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try {
      if (role.id) await api.patch(`/admin/roles/${role.id}`, { name: f.name, permissions: f.permissions });
      else await api.post("/admin/roles", { key: f.key, name: f.name, permissions: f.permissions });
      onSaved(); onClose();
    } catch (e: any) { setError(e.message); }
  }
  const toggle = (k: string) => setF({ ...f, permissions: f.permissions.includes(k) ? f.permissions.filter((p: string) => p !== k) : [...f.permissions, k] });
  return (
    <Dialog open onClose={onClose} title={role.id ? `Edit role ${role.name}` : "New custom role"} wide>
      <div className="space-y-3">
        <ErrorNote error={error} />
        <div className="grid grid-cols-2 gap-3">
          <Field label="Key"><Input value={f.key} disabled={!!role.id} onChange={(e) => setF({ ...f, key: e.target.value })} /></Field>
          <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        </div>
        <div className="grid grid-cols-2 gap-1 md:grid-cols-3">
          {perms.map((p: any) => <label key={p.key} className="flex items-start gap-2 text-xs"><input type="checkbox" className="mt-0.5" checked={f.permissions.includes(p.key)} onChange={() => toggle(p.key)} /><span><b>{p.key}</b><br /><span className="text-slate-500">{p.description}</span></span></label>)}
        </div>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save}>Save</Button></div>
      </div>
    </Dialog>
  );
}

function Workflows() {
  const { can } = useMe();
  const { data, reload } = useApi<any[]>("/config/workflows");
  const [edit, setEdit] = useState<any>(null);
  return (
    <Card>
      <CardHeader title="Workflow definitions" description="Steps with the same order run in parallel. Conditions, roles, signature meanings and minimum approvals are configurable. Changes create a new definition version; running instances keep their snapshot." />
      {!data ? <Spinner /> : (
        <div className="divide-y divide-slate-100">
          {data.map((w) => (
            <div key={w.id} className="p-4">
              <div className="flex items-center justify-between">
                <div><span className="font-medium">{w.name}</span> <span className="text-xs text-slate-500">· {label(w.entity_type)}{w.doc_type_key ? ` · ${w.doc_type_key}` : ""}{w.project_id ? " · project-specific" : w.site_id ? " · site-specific" : ""} · v{w.definition_version} · due {w.due_days} days</span></div>
                <div className="flex items-center gap-2">{!w.is_active && <Badge tone="obsolete">inactive</Badge>}{can("workflow.manage") && <Button size="sm" variant="ghost" onClick={() => setEdit(w)}>Edit</Button>}</div>
              </div>
              <ol className="mt-2 flex flex-wrap gap-2">
                {w.steps.map((s: any, i: number) => (
                  <li key={i} className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs">
                    <span className="text-slate-400">{s.order}.</span> {s.name} <span className="text-slate-500">({label(s.meaning)}; {s.roles.map(label).join(" / ")}{s.min_approvals > 1 ? `; ${s.min_approvals} approvals` : ""})</span>
                    {s.condition && <span className="ml-1 text-violet-700">if {s.condition.field} {s.condition.op} {JSON.stringify(s.condition.value)}</span>}
                  </li>
                ))}
              </ol>
            </div>
          ))}
        </div>
      )}
      {edit && <WorkflowDialog wf={edit} onClose={() => setEdit(null)} onSaved={reload} />}
    </Card>
  );
}

function WorkflowDialog({ wf, onClose, onSaved }: any) {
  const [steps, setSteps] = useState(JSON.stringify(wf.steps, null, 2));
  const [due, setDue] = useState(wf.due_days);
  const [active, setActive] = useState(wf.is_active);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    try {
      await api.patch(`/config/workflows/${wf.id}`, { steps: JSON.parse(steps), due_days: Number(due), is_active: active });
      onSaved(); onClose();
    } catch (e: any) { setError(e instanceof SyntaxError ? `Invalid JSON: ${e.message}` : e.message); }
  }
  return (
    <Dialog open onClose={onClose} title={`Edit workflow – ${wf.name}`} wide>
      <div className="space-y-3">
        <ErrorNote error={error} />
        <Field label="Steps (JSON)" hint='Each step: {"order", "name", "meaning", "roles": [...], "min_approvals", optional "condition": {"field","op","value"}}. Validated server-side.'><Textarea rows={16} className="font-mono text-xs" value={steps} onChange={(e) => setSteps(e.target.value)} /></Field>
        <div className="flex gap-4">
          <Field label="Due (days)"><Input type="number" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
          <label className="mt-6 flex items-center gap-2 text-sm"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> Active</label>
        </div>
        <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save}>Save new version</Button></div>
      </div>
    </Dialog>
  );
}

function Settings() {
  const { data, reload } = useApi<any>("/admin/settings");
  const [f, setF] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  if (!data) return <Spinner />;
  const s = f ?? data.settings;
  async function save() {
    try { await api.put("/admin/settings", s); setMsg("Saved."); setF(null); reload(); } catch (e: any) { setMsg(e.message); }
  }
  return (
    <Card>
      <CardHeader title="Organisation settings" />
      <CardBody className="space-y-4">
        {msg && <div className="text-sm">{msg}</div>}
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!s.sod_author_cannot_approve} onChange={(e) => setF({ ...s, sod_author_cannot_approve: e.target.checked })} /> Segregation of duties: the author/submitter cannot approve their own record</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!s.sod_distinct_signers} onChange={(e) => setF({ ...s, sod_distinct_signers: e.target.checked })} /> Distinct signers: one person cannot sign more than one step of the same workflow</label>
        <Field label="Record retention (years)" className="w-48"><Input type="number" value={s.data_retention_years ?? ""} onChange={(e) => setF({ ...s, data_retention_years: Number(e.target.value) })} /></Field>
        <div>
          <div className="mb-1 text-xs font-medium">Signature meanings (shown in signature manifestation)</div>
          <div className="grid gap-2 md:grid-cols-2">
            {Object.entries(s.signature_meanings ?? {}).map(([k, v]: any) => <Field key={k} label={label(k)}><Input value={v} onChange={(e) => setF({ ...s, signature_meanings: { ...s.signature_meanings, [k]: e.target.value } })} /></Field>)}
          </div>
        </div>
        <div className="flex justify-end"><Button onClick={save} disabled={!f}>Save settings</Button></div>
      </CardBody>
    </Card>
  );
}

function Config() {
  const types = useApi<any[]>("/config/document-types");
  const tpls = useApi<any[]>("/config/document-templates");
  const meths = useApi<any[]>("/config/risk-methodologies");
  const sites = useApi<any[]>("/sites");
  const [tpl, setTpl] = useState<any>(null);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card><CardHeader title="Sites" /><Table head={["Code", "Name", "Type"]}>{(sites.data ?? []).map((s) => <tr key={s.id}><Td className="font-mono text-xs">{s.code}</Td><Td>{s.name}</Td><Td className="text-xs">{label(s.site_type)}</Td></tr>)}</Table></Card>
      <Card><CardHeader title="Risk methodologies" /><Table head={["Name", "Method", "Acceptance"]}>{(meths.data ?? []).map((m) => <tr key={m.id}><Td>{m.name}</Td><Td className="text-xs">{m.method_type} v{m.method_version}</Td><Td className="text-xs">≤ {m.acceptance_rule?.max_acceptable_level}</Td></tr>)}</Table></Card>
      <Card><CardHeader title="Document types" description="Numbering pattern and section generator per type." /><Table head={["Key", "Name", "Numbering", "Generator"]}>{(types.data ?? []).map((t) => <tr key={t.id}><Td className="font-mono text-xs">{t.key}</Td><Td className="text-xs">{t.name}</Td><Td className="font-mono text-[10px]">{t.numbering_pattern}</Td><Td className="text-xs">{t.generator ?? "—"}</Td></tr>)}</Table></Card>
      <Card><CardHeader title="Document templates" description="Versioned Markdown templates with {{placeholders}} and {{section:…}} generators." /><Table head={["Type", "Template", "Version", "Status"]}>{(tpls.data ?? []).map((t) => <tr key={t.id} className="cursor-pointer hover:bg-slate-50" onClick={() => setTpl(t)}><Td className="font-mono text-xs">{t.doc_type_key}</Td><Td className="text-xs">{t.name}</Td><Td className="text-xs">v{t.template_version}</Td><Td><Badge>{t.status}</Badge></Td></tr>)}</Table></Card>
      {tpl && <Dialog open wide onClose={() => setTpl(null)} title={`${tpl.name} v${tpl.template_version}`}><pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-3 text-xs">{tpl.body}</pre></Dialog>}
    </div>
  );
}

function Modules() {
  const { data } = useApi<Record<string, string>>("/modules");
  return (
    <Card>
      <CardHeader title="Implementation status" description="Reported by the backend so the UI never overstates what is implemented." />
      <Table head={["Module", "Status"]}>
        {Object.entries(data ?? {}).map(([k, v]) => <tr key={k}><Td>{k}</Td><Td className="text-xs">{v.startsWith("implemented") ? <Badge tone="approved">{v}</Badge> : v.startsWith("partial") || v.startsWith("documented") ? <Badge tone="pending">{v}</Badge> : <Badge tone="obsolete">{v}</Badge>}</Td></tr>)}
      </Table>
    </Card>
  );
}

function Platform() {
  const { data, reload } = useApi<any[]>("/platform/tenants");
  const [f, setF] = useState({ name: "", slug: "", admin_email: "", admin_name: "", admin_password: "" });
  const [msg, setMsg] = useState<string | null>(null);
  async function create() {
    try { await api.post("/platform/tenants", f); setMsg("Tenant provisioned with default roles, workflows, templates and methodologies."); reload(); } catch (e: any) { setMsg(e.message); }
  }
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card><CardHeader title="Tenants" /><Table head={["Name", "Slug", "Status"]}>{(data ?? []).map((t) => <tr key={t.id}><Td>{t.name}</Td><Td className="font-mono text-xs">{t.slug}</Td><Td><Badge>{t.status}</Badge></Td></tr>)}</Table></Card>
      <Card><CardHeader title="Provision tenant" /><CardBody className="space-y-2">
        {msg && <div className="text-sm">{msg}</div>}
        {Object.keys(f).map((k) => <Field key={k} label={label(k)}><Input type={k.includes("password") ? "password" : "text"} value={(f as any)[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>)}
        <Button onClick={create}>Provision</Button>
      </CardBody></Card>
    </div>
  );
}
