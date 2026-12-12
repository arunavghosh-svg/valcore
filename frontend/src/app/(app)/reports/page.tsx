"use client";
import Link from "next/link";
import { useState } from "react";
import { Download } from "lucide-react";
import { download } from "@/lib/api";
import { ProjectSelect } from "@/components/gxp";
import { Button, Card, CardBody, CardHeader, PageHeader } from "@/components/ui";
export default function Page() {
  const [project, setProject] = useState("");
  return (
    <div className="space-y-4">
      <PageHeader title="Reports" subtitle="Exports and inspection-readiness outputs available in this release." />
      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader title="Traceability matrix (XLSX)" description="Requirement → risk → test → execution → deviation, with gap sheet." />
          <CardBody className="flex items-center gap-2"><ProjectSelect value={project} onChange={setProject} /><Button disabled={!project} onClick={() => download(`/trace/matrix.xlsx?project_id=${project}`)}><Download size={14} /> Export</Button></CardBody>
        </Card>
        <Card>
          <CardHeader title="Controlled documents (PDF / DOCX)" description="Any document version with signature manifestation; drafts are watermarked." />
          <CardBody><Link href="/documents" className="text-sm text-brand-700 hover:underline">Open document register →</Link></CardBody>
        </Card>
        <Card>
          <CardHeader title="Audit trail" description="Filterable audit trail with hash-chain integrity verification." />
          <CardBody><Link href="/audit" className="text-sm text-brand-700 hover:underline">Open audit trail →</Link></CardBody>
        </Card>
        <Card>
          <CardHeader title="Not yet implemented" />
          <CardBody className="text-sm text-slate-600">Scheduled reports, configurable report builder, inspection-readiness pack and portfolio PDF reports are planned for roadmap Phase 5.</CardBody>
        </Card>
      </div>
    </div>
  );
}
