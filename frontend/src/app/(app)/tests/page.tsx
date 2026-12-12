"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { label, fmtDateTime } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { ProjectSelect, useDirectory } from "@/components/gxp";
import { TestCasesModule } from "@/components/modules/tests";
import { Badge, Card, CardHeader, PageHeader, Spinner, Table, Tabs, Td } from "@/components/ui";

export default function Page() {
  const projects = useApi<any[]>("/projects");
  const [project, setProject] = useState("");
  const [tab, setTab] = useState("cases");
  useEffect(() => { if (!project && projects.data?.length) setProject(projects.data[0].id); }, [projects.data, project]);
  return (
    <div className="space-y-4">
      <PageHeader title="Test management" subtitle="Test design, controlled execution with evidence, review and approval." actions={<ProjectSelect value={project} onChange={setProject} />} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: "cases", label: "Test cases" }, { key: "runs", label: "Executions" }]} />
      {project && (tab === "cases" ? <TestCasesModule key={project} projectId={project} /> : <Executions key={project} projectId={project} />)}
    </div>
  );
}

function Executions({ projectId }: { projectId: string }) {
  const { data } = useApi<any[]>(`/executions?project_id=${projectId}`);
  const { name } = useDirectory();
  return (
    <Card>
      <CardHeader title="Test executions" description="Each run is bound to the test case version executed." />
      {!data ? <Spinner /> : (
        <Table head={["Test", "Run", "Environment", "Tester", "Started", "Result", "Status"]} empty={!data.length}>
          {data.map((e) => (
            <tr key={e.id} className="hover:bg-slate-50">
              <Td><Link href={`/executions/${e.id}`} className="text-brand-700 hover:underline">{e.test_code} – {e.test_title}</Link></Td>
              <Td className="text-xs">#{e.run_number} (TC v{e.test_case_version})</Td>
              <Td className="text-xs">{e.environment ?? "—"}</Td>
              <Td className="text-xs">{name(e.executed_by)}</Td>
              <Td className="text-xs">{fmtDateTime(e.started_at)}</Td>
              <Td>{e.result ? <Badge>{e.result}</Badge> : "—"}</Td>
              <Td><Badge>{label(e.status)}</Badge></Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}
