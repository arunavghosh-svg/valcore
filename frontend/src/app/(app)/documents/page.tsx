"use client";
import { DocumentsModule } from "@/components/modules/documents";
import { PageHeader } from "@/components/ui";

export default function Page() {
  return (
    <div className="space-y-4">
      <PageHeader title="Document management" subtitle="Controlled validation deliverables: templates, versioning, review/approval workflows and e-signatures." />
      <DocumentsModule />
    </div>
  );
}
