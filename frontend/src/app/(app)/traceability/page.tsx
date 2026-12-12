"use client";
import { useEffect, useState } from "react";
import { ProjectSelect } from "@/components/gxp";
import { TraceModule } from "@/components/modules/trace";
import { PageHeader } from "@/components/ui";
import { useApi } from "@/lib/hooks";

export default function Page() {
  const projects = useApi<any[]>("/projects");
  const [project, setProject] = useState("");
  useEffect(() => { if (!project && projects.data?.length) setProject(projects.data[0].id); }, [projects.data, project]);
  return (
    <div className="space-y-4">
      <PageHeader title="Traceability" subtitle="Bidirectional trace links, live matrix and automatic gap detection." actions={<ProjectSelect value={project} onChange={setProject} />} />
      {project && <TraceModule key={project} projectId={project} />}
    </div>
  );
}
