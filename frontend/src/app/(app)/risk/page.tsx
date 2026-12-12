"use client";
import { useState } from "react";
import { ProjectSelect } from "@/components/gxp";
import { RiskAssessmentsModule, RiskRegister } from "@/components/modules/risk";
import { PageHeader, Tabs } from "@/components/ui";

export default function RiskPage() {
  const [project, setProject] = useState("");
  const [tab, setTab] = useState("assessments");
  return (
    <div className="space-y-4">
      <PageHeader title="Quality risk management" subtitle="ICH Q9(R1)-aligned risk assessments with configurable scoring and formal risk acceptance." actions={<ProjectSelect value={project} onChange={setProject} allowAll />} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "assessments", label: "Assessments" }, { key: "register", label: "Risk register" }]} />
      {tab === "assessments" ? <RiskAssessmentsModule key={project} projectId={project || undefined} /> : <RiskRegister key={project} projectId={project || undefined} />}
    </div>
  );
}
