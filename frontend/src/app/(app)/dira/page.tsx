"use client";
import { RiskAssessmentsModule } from "@/components/modules/risk";
import { PageHeader } from "@/components/ui";
export default function Page() {
  return (
    <div className="space-y-4">
      <PageHeader title="Data integrity risk assessment (DIRA)" subtitle="Data-flow based ALCOA+ risk assessments." />
      <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
        <b>Partially implemented.</b> DIRAs are currently recorded as risk assessments of type “dira” using the configurable risk engine, item scoring, risk acceptance and approval workflow.
        Dedicated data-flow mapping, ALCOA+ attribute checklists per data lifecycle stage and DI control libraries are <b>not yet implemented</b> (roadmap Phase 3).
      </div>
      <RiskAssessmentsModule type="dira" />
    </div>
  );
}
