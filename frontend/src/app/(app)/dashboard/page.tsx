"use client";
import Link from "next/link";
import { useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, Info } from "lucide-react";
import { fmtDate, label } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { Badge, Card, CardBody, CardHeader, ErrorNote, PageHeader, Progress, RISK_COLORS, Spinner, Table, Td } from "@/components/ui";

const STATUS_COLORS: Record<string, string> = { validated: "#257de0", in_validation: "#6a4ce2", planned: "#00b894", requires_revalidation: "#f47230", not_validated: "#f2a600", retired: "#ee7fac" };

function Kpi({ label, value, hint, href, tone }: { label: string; value: React.ReactNode; hint?: string; href?: string; tone?: "warn" | "ok" }) {
  const body = (
    <Card className="h-full p-4 transition-colors hover:border-brand-500">
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className="mt-1 flex items-center gap-2 text-2xl font-semibold tabular-nums text-slate-900">
        {value}
        {tone === "warn" && <AlertTriangle size={16} className="text-status-serious" aria-label="needs attention" />}
        {tone === "ok" && <CheckCircle2 size={16} className="text-status-good" aria-label="ok" />}
      </div>
      {hint && <div className="mt-0.5 text-[11px] text-slate-500">{hint}</div>}
    </Card>
  );
  return href ? <Link href={href}>{body}</Link> : body;
}

/** Horizontal stacked bar with 2px gaps, legend + direct values; hover shows a tooltip. */
function StackedBar({ data, colors, ariaLabel }: { data: Record<string, number>; colors: Record<string, string>; ariaLabel: string }) {
  const [hover, setHover] = useState<string | null>(null);
  const entries = Object.entries(data).filter(([, v]) => v > 0);
  const total = entries.reduce((s, [, v]) => s + v, 0);
  if (!total) return <p className="text-sm text-slate-500">No data.</p>;
  return (
    <div>
      <div className="relative flex h-6 w-full gap-[2px]" role="img" aria-label={ariaLabel}>
        {entries.map(([k, v], i) => (
          <div
            key={k}
            onMouseEnter={() => setHover(k)}
            onMouseLeave={() => setHover(null)}
            className="h-full transition-opacity"
            style={{ width: `${(v / total) * 100}%`, background: colors[k] ?? "#94a3b8", opacity: hover && hover !== k ? 0.45 : 1, borderTopLeftRadius: i === 0 ? 4 : 0, borderBottomLeftRadius: i === 0 ? 4 : 0, borderTopRightRadius: i === entries.length - 1 ? 4 : 0, borderBottomRightRadius: i === entries.length - 1 ? 4 : 0 }}
          />
        ))}
        {hover && (
          <div className="pointer-events-none absolute -top-9 left-1/2 -translate-x-1/2 whitespace-nowrap rounded bg-slate-900 px-2 py-1 text-xs text-white shadow">
            {label(hover)}: <b>{data[hover]}</b> ({Math.round((data[hover] / total) * 100)}%)
          </div>
        )}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-700">
        {Object.entries(data).map(([k, v]) => (
          <li key={k} className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: colors[k] ?? "#94a3b8" }} aria-hidden />
            {label(k)} <span className="font-semibold tabular-nums">{v}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function Dashboard() {
  const { data, error } = useApi<any>("/dashboard");
  const [tableView, setTableView] = useState(false);
  if (error) return <ErrorNote error={error} />;
  if (!data) return <Spinner />;
  const k = data.kpis;
  return (
    <div className="space-y-5">
      <PageHeader title="Validation dashboard" subtitle="Live portfolio view across projects, systems and quality events." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
        <Kpi label="Active projects" value={k.active_projects} hint={`${k.total_projects} total`} href="/projects" />
        <Kpi label="Pending approvals" value={k.pending_approvals} hint={`${k.overdue_workflows} overdue`} href="/approvals" tone={k.overdue_workflows ? "warn" : undefined} />
        <Kpi label="Validation completion" value={`${k.validation_completion_pct}%`} hint="weighted across active projects" />
        <Kpi label="GxP systems in compliant state" value={`${k.compliance_pct}%`} hint={`${k.systems_compliant} of ${k.systems_total}: validated, review not overdue`} href="/systems" />
        <Kpi label="Open deviations" value={k.open_deviations} href="/deviations" tone={k.open_deviations ? "warn" : "ok"} />
        <Kpi label="Overdue periodic reviews" value={k.overdue_periodic_reviews} href="/periodic-review" tone={k.overdue_periodic_reviews ? "warn" : "ok"} />
        <Kpi label="Documents due for review" value={k.expiring_documents} hint="next 30 days" href="/documents" />
        <Kpi label="Outstanding CAPAs" value={<span className="text-base text-slate-400">n/a</span>} hint={data.not_yet_available?.outstanding_capas} />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Risk distribution" description="Current level of every risk item (residual where scored, otherwise initial)." />
          <CardBody><StackedBar data={data.risk_distribution} colors={RISK_COLORS} ariaLabel="Risk distribution by level" /></CardBody>
        </Card>
        <Card>
          <CardHeader title="System validation status" description="All active systems and equipment in the inventory." />
          <CardBody><StackedBar data={data.validation_status} colors={STATUS_COLORS} ariaLabel="Validation status of systems" /></CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Project progress" description="Completion = approved requirements, reviewed test executions and approved documents." actions={<button className="text-xs text-brand-700 hover:underline" onClick={() => setTableView(!tableView)}>{tableView ? "Bar view" : "Table view"}</button>} />
        {tableView ? (
          <Table head={["Project", "Strategy", "Phase", "Completion", "Target date"]}>
            {data.project_progress.map((p: any) => (
              <tr key={p.id}><Td>{p.code} – {p.name}</Td><Td>{label(p.strategy)}</Td><Td>{label(p.status)}</Td><Td className="tabular-nums">{p.completion_pct}%</Td><Td>{fmtDate(p.target_end_date)}</Td></tr>
            ))}
          </Table>
        ) : (
          <CardBody className="space-y-3">
            {data.project_progress.map((p: any) => (
              <Link key={p.id} href={`/projects/${p.id}`} className="grid grid-cols-12 items-center gap-3 rounded px-1 py-1 text-sm hover:bg-slate-50">
                <div className="col-span-5 truncate"><span className="text-slate-500">{p.code}</span> {p.name}</div>
                <div className="col-span-2"><Badge tone="in_progress">{p.status}</Badge></div>
                <div className="col-span-4"><Progress value={p.completion_pct} /></div>
                <div className="col-span-1 text-right text-xs text-slate-500">{fmtDate(p.target_end_date)}</div>
              </Link>
            ))}
          </CardBody>
        )}
      </Card>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card>
          <CardHeader title="Equipment qualification" />
          <Table head={["Asset", "Status", "Calibration due"]} empty={!data.qualification_status.length}>
            {data.qualification_status.map((q: any) => (
              <tr key={q.id}><Td><Link className="hover:underline" href={`/systems/${q.id}`}>{q.code} {q.name}</Link></Td><Td><Badge>{q.validation_status}</Badge></Td><Td className="text-xs">{fmtDate(q.calibration_due)}</Td></tr>
            ))}
          </Table>
        </Card>
        <Card>
          <CardHeader title="Overdue periodic reviews" />
          <Table head={["System", "Due"]} empty={!data.overdue_reviews.length}>
            {data.overdue_reviews.map((r: any) => (
              <tr key={r.id}><Td><Link className="hover:underline" href={`/systems/${r.id}`}>{r.code} {r.name}</Link></Td><Td className="text-xs text-red-700"><Clock size={11} className="mr-1 inline" />{fmtDate(r.due)}</Td></tr>
            ))}
          </Table>
        </Card>
        <Card>
          <CardHeader title="Open deviations" />
          <Table head={["Deviation", "Severity"]} empty={!data.open_deviations.length}>
            {data.open_deviations.map((d: any) => (
              <tr key={d.id}><Td><Link className="hover:underline" href="/deviations">{d.code} {d.title}</Link></Td><Td><Badge>{d.severity}</Badge></Td></tr>
            ))}
          </Table>
        </Card>
      </div>
      <p className="flex items-center gap-1 text-[11px] text-slate-500"><Info size={11} /> KPIs are computed live from records in this tenant; no figures are estimated.</p>
    </div>
  );
}
