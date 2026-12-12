"use client";
import Link from "next/link";
import { useState } from "react";
import { Plus } from "lucide-react";
import { fmtDate, label } from "@/lib/api";
import { SYSTEM_TYPES, VALIDATION_STATUSES } from "@/lib/constants";
import { useApi, useMe } from "@/lib/hooks";
import { SystemForm } from "@/components/modules/systems";
import { Badge, Button, Card, Input, PageHeader, Select, Spinner, Table, Td } from "@/components/ui";

export default function Systems() {
  const { can } = useMe();
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [vs, setVs] = useState("");
  const [gxp, setGxp] = useState("");
  const qs = new URLSearchParams({ ...(q && { q }), ...(type && { system_type: type }), ...(vs && { validation_status: vs }), ...(gxp && { gxp_relevant: gxp }) });
  const { data, reload } = useApi<any[]>(`/systems?${qs}`);
  const [open, setOpen] = useState(false);
  const today = new Date().toISOString().slice(0, 10);
  return (
    <div>
      <PageHeader title="GxP system inventory" subtitle="Computerised systems, infrastructure, equipment and instruments with GxP classification and lifecycle status." actions={can("system.write") && <Button onClick={() => setOpen(true)}><Plus size={14} /> Register system</Button>} />
      <Card>
        <div className="flex flex-wrap gap-2 border-b border-slate-100 p-3">
          <Input className="w-56" placeholder="Search name, code, supplier…" value={q} onChange={(e) => setQ(e.target.value)} />
          <Select className="w-40" value={type} onChange={(e) => setType(e.target.value)} placeholder="All types" options={SYSTEM_TYPES} />
          <Select className="w-48" value={vs} onChange={(e) => setVs(e.target.value)} placeholder="All validation statuses" options={VALIDATION_STATUSES} />
          <Select className="w-36" value={gxp} onChange={(e) => setGxp(e.target.value)} placeholder="GxP: any" options={["yes", "no", "tbd"]} />
        </div>
        {!data ? <Spinner /> : (
          <Table head={["Code", "Name", "Type", "GAMP", "GxP", "Impact", "Criticality", "ER/ES", "Validation", "Periodic review"]} empty={!data.length}>
            {data.map((s) => (
              <tr key={s.id} className="hover:bg-slate-50">
                <Td className="font-mono text-xs">{s.system_code}</Td>
                <Td><Link href={`/systems/${s.id}`} className="font-medium text-brand-700 hover:underline">{s.name}</Link><div className="text-xs text-slate-500">{s.supplier ?? s.manufacturer} {s.software_version && `· v${s.software_version}`}</div></Td>
                <Td className="text-xs">{label(s.system_type)}</Td>
                <Td className="text-xs">{s.gamp_category}</Td>
                <Td className="text-xs">{label(s.gxp_relevant)}</Td>
                <Td className="text-xs">{label(s.impact_type)}</Td>
                <Td className="text-xs">{label(s.criticality)}</Td>
                <Td className="text-xs">{s.has_electronic_records ? "ER" : "–"}/{s.has_electronic_signatures ? "ES" : "–"}</Td>
                <Td><Badge>{s.validation_status}</Badge></Td>
                <Td className={`text-xs ${s.next_periodic_review && s.next_periodic_review < today ? "font-medium text-red-700" : ""}`}>{fmtDate(s.next_periodic_review)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <SystemForm open={open} onClose={() => setOpen(false)} onSaved={reload} />
    </div>
  );
}
