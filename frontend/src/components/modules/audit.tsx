"use client";
import { useState } from "react";
import { fmtDateTime, label } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { Button, Card, CardHeader, Spinner, Table, Td } from "@/components/ui";

function Changes({ c }: { c: any }) {
  if (!c || !Object.keys(c).length) return <span className="text-slate-400">—</span>;
  return (
    <div className="space-y-0.5">
      {Object.entries(c).slice(0, 8).map(([k, v]: any) => (
        <div key={k} className="text-[11px]"><span className="text-slate-500">{k}:</span> {v && typeof v === "object" && ("new" in v || "old" in v) ? <>{"old" in v && <><span className="text-red-700 line-through">{String(JSON.stringify(v.old)).slice(0, 60)}</span> → </>}<span className="text-emerald-700">{String(JSON.stringify(v.new) ?? "∅").slice(0, 60)}</span></> : <span>{String(JSON.stringify(v)).slice(0, 80)}</span>}</div>
      ))}
      {Object.keys(c).length > 8 && <div className="text-[10px] text-slate-400">+{Object.keys(c).length - 8} more fields</div>}
    </div>
  );
}

export function AuditTable({ entityType, entityId, action, userId }: { entityType?: string; entityId?: string; action?: string; userId?: string }) {
  const [offset, setOffset] = useState(0);
  const qs = new URLSearchParams({ limit: "50", offset: String(offset), ...(entityType && { entity_type: entityType }), ...(entityId && { entity_id: entityId }), ...(action && { action }), ...(userId && { user_id: userId }) });
  const { data } = useApi<any>(`/audit?${qs}`);
  return (
    <Card>
      <CardHeader title="Audit trail" description="Append-only, hash-chained record of who did what, when and why (UTC)." actions={data && <span className="text-xs text-slate-500">{data.total} events</span>} />
      {!data ? <Spinner /> : (
        <>
          <Table head={["#", "When (UTC)", "User", "Action", "Record", "Changes", "Reason"]} empty={!data.items.length}>
            {data.items.map((e: any) => (
              <tr key={e.id}>
                <Td className="text-xs tabular-nums text-slate-500">{e.seq}</Td>
                <Td className="whitespace-nowrap text-xs">{fmtDateTime(e.occurred_at)}</Td>
                <Td className="text-xs">{e.user_name ?? "system"}</Td>
                <Td className="text-xs font-medium">{label(e.action)}</Td>
                <Td className="text-xs">{label(e.entity_type)}<div className="font-mono text-[10px] text-slate-400">{e.entity_id?.slice(0, 8)}</div></Td>
                <Td className="max-w-[420px]"><Changes c={e.changes} /></Td>
                <Td className="text-xs">{e.reason ?? "—"}</Td>
              </tr>
            ))}
          </Table>
          <div className="flex justify-end gap-2 border-t border-slate-100 p-2">
            <Button size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Newer</Button>
            <Button size="sm" variant="outline" disabled={offset + 50 >= data.total} onClick={() => setOffset(offset + 50)}>Older</Button>
          </div>
        </>
      )}
    </Card>
  );
}
