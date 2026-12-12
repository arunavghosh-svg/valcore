"use client";
import Link from "next/link";
import { fmtDate, label } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { Badge, Card, CardHeader, PageHeader, Spinner, Table, Td } from "@/components/ui";
export default function Page() {
  const { data } = useApi<any[]>("/systems?gxp_relevant=yes");
  const today = new Date().toISOString().slice(0, 10);
  const rows = (data ?? []).filter((s) => s.next_periodic_review).sort((a, b) => a.next_periodic_review.localeCompare(b.next_periodic_review));
  return (
    <div className="space-y-4">
      <PageHeader title="Periodic review & continuous assurance" subtitle="Review schedule for GxP systems." />
      <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
        <b>Not yet implemented (roadmap Phase 4):</b> periodic review records, review checklists (audit-trail review, access review, incidents, changes, backups), review reports and continuous-assurance indicators.
        Below is the <b>real</b> review schedule from the system inventory, maintained on each system record.
      </div>
      <Card>
        <CardHeader title="Review schedule" />
        {!data ? <Spinner /> : (
          <Table head={["System", "Criticality", "Validation status", "Last validated", "Next review", ""]} empty={!rows.length}>
            {rows.map((s) => (
              <tr key={s.id}>
                <Td><Link className="text-brand-700 hover:underline" href={`/systems/${s.id}`}>{s.system_code} {s.name}</Link></Td>
                <Td className="text-xs">{label(s.criticality)}</Td>
                <Td><Badge>{s.validation_status}</Badge></Td>
                <Td className="text-xs">{fmtDate(s.last_validated_on)}</Td>
                <Td className="text-xs">{fmtDate(s.next_periodic_review)}</Td>
                <Td>{s.next_periodic_review < today ? <Badge tone="failed">overdue</Badge> : <Badge tone="planned">scheduled</Badge>}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}
