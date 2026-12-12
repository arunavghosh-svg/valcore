"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ProjectSelect } from "@/components/gxp";
import { RequirementsModule } from "@/components/modules/requirements";
import { Card, CardBody, PageHeader } from "@/components/ui";
import { useApi } from "@/lib/hooks";

function Inner() {
  const params = useSearchParams();
  const projects = useApi<any[]>("/projects");
  const [project, setProject] = useState(params.get("project") ?? "");
  const [openId, setOpenId] = useState<string | null>(params.get("open"));
  useEffect(() => {
    // Resolve the project of a deep-linked requirement.
    if (openId && !project) import("@/lib/api").then(({ api }) => api.get(`/requirements/${openId}`).then((r) => setProject(r.project_id)).catch(() => setOpenId(null)));
    else if (!project && projects.data?.length) setProject(projects.data[0].id);
  }, [openId, project, projects.data]);
  return (
    <div className="space-y-4">
      <PageHeader title="Requirements management" subtitle="User, functional and design specifications with approval workflow and controlled change." actions={<ProjectSelect value={project} onChange={(v) => { setOpenId(null); setProject(v); }} />} />
      {project ? <RequirementsModule key={project} projectId={project} openId={openId} /> : <Card><CardBody className="text-sm text-slate-500">Select a project.</CardBody></Card>}
    </div>
  );
}
export default function Page() { return <Suspense><Inner /></Suspense>; }
