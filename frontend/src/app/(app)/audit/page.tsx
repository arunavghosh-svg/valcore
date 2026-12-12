"use client";
import { useState } from "react";
import { ShieldCheck, ShieldX } from "lucide-react";
import { api } from "@/lib/api";
import { AuditTable } from "@/components/modules/audit";
import { Button, Card, CardBody, Input, PageHeader } from "@/components/ui";

export default function AuditPage() {
  const [entity, setEntity] = useState("");
  const [action, setAction] = useState("");
  const [verify, setVerify] = useState<any>(null);
  return (
    <div className="space-y-4">
      <PageHeader title="Audit trail" subtitle="Secure, computer-generated, time-stamped audit trail (append-only at database level)." actions={<Button variant="outline" onClick={() => api.get("/audit/verify").then(setVerify).catch((e) => setVerify({ valid: false, error: e.message }))}>Verify hash chain</Button>} />
      {verify && (
        <Card><CardBody className="flex items-center gap-2 text-sm">
          {verify.valid ? <ShieldCheck className="text-status-good" /> : <ShieldX className="text-status-critical" />}
          {verify.valid ? <span><b>Chain intact.</b> {verify.events_checked} events verified{verify.head_hash ? <> · head <code className="text-xs">{verify.head_hash.slice(0, 16)}…</code></> : null}</span> : <span><b>Integrity failure</b> {verify.broken_at_seq ? `at event #${verify.broken_at_seq}` : ""} {verify.error ?? verify.reason ?? ""}</span>}
        </CardBody></Card>
      )}
      <div className="flex gap-2">
        <Input className="w-56" placeholder="Entity type (e.g. requirements)" value={entity} onChange={(e) => setEntity(e.target.value)} />
        <Input className="w-56" placeholder="Action (e.g. electronic_signature)" value={action} onChange={(e) => setAction(e.target.value)} />
      </div>
      <AuditTable key={entity + action} entityType={entity || undefined} action={action || undefined} />
    </div>
  );
}
