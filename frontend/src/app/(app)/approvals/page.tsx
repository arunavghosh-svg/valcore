"use client";
import Link from "next/link";
import { useState } from "react";
import { PenLine } from "lucide-react";
import { fmtDate, label } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { SignDialog, useDirectory } from "@/components/gxp";
import { Badge, Button, Card, CardHeader, ErrorNote, PageHeader, Spinner, Table, Td } from "@/components/ui";

const LINK: Record<string, (i: any) => string> = {
  document_version: (i) => `/workflows/${i.id}`,
  requirement: (i) => `/requirements?open=${i.entity_id}`,
  test_case: (i) => `/tests/${i.entity_id}`,
  test_execution: (i) => `/executions/${i.entity_id}`,
  risk_assessment: (i) => `/risk/${i.entity_id}`,
  gxp_assessment: (i) => `/assessments/${i.entity_id}`,
};

export default function Approvals() {
  const { data, error, reload } = useApi<any[]>("/workflows/my-tasks");
  const all = useApi<any[]>("/workflows?status=active");
  const { name } = useDirectory();
  const [task, setTask] = useState<any>(null);
  const today = new Date().toISOString().slice(0, 10);
  return (
    <div className="space-y-4">
      <PageHeader title="My approvals" subtitle="Workflow tasks you are eligible to sign, based on your roles. Segregation-of-duties rules are enforced at signing." />
      <ErrorNote error={error} />
      <Card>
        <CardHeader title="Awaiting my signature" />
        {!data ? <Spinner /> : (
          <Table head={["Record", "Step", "Meaning", "Submitted by", "Due", ""]} empty={!data.length}>
            {data.map((t) => (
              <tr key={t.id}>
                <Td><RecordLink inst={t.instance} /><div className="text-[11px] text-slate-500">{label(t.instance.entity_type)} · v{t.instance.entity_version}</div></Td>
                <Td>{t.step_name}</Td>
                <Td className="text-xs">{label(t.meaning)}</Td>
                <Td className="text-xs">{name(t.instance.started_by)}</Td>
                <Td className={`text-xs ${t.due_date && t.due_date < today ? "font-medium text-red-700" : ""}`}>{fmtDate(t.due_date)}{t.due_date && t.due_date < today ? " (overdue)" : ""}</Td>
                <Td><Button size="sm" onClick={() => setTask(t)}><PenLine size={13} /> Review & sign</Button></Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <Card>
        <CardHeader title="All active workflows" description="Organisation-wide view of records currently in review." />
        <Table head={["Record", "Workflow", "Current step", "Started", "Due"]} empty={!all.data?.length}>
          {(all.data ?? []).map((i) => (
            <tr key={i.id}>
              <Td><RecordLink inst={{ ...i, id: i.id }} /></Td>
              <Td className="text-xs">{i.definition_snapshot?.name}</Td>
              <Td className="text-xs">{i.tasks.filter((t: any) => t.status === "pending").map((t: any) => t.step_name).join(", ")}</Td>
              <Td className="text-xs">{name(i.started_by)}</Td>
              <Td className="text-xs">{fmtDate(i.due_date)}</Td>
            </tr>
          ))}
        </Table>
      </Card>
      <SignDialog task={task} onClose={() => setTask(null)} onDone={() => { setTask(null); reload(); all.reload(); }} />
    </div>
  );
}

function RecordLink({ inst }: { inst: any }) {
  if (inst.entity_type === "document_version") return <DocLink inst={inst} />;
  const href = LINK[inst.entity_type]?.(inst);
  return href ? <Link href={href} className="font-medium text-brand-700 hover:underline">{inst.title}</Link> : <span>{inst.title}</span>;
}

function DocLink({ inst }: { inst: any }) {
  // Resolve the document from the version via the workflow's project documents list.
  const num = inst.title?.split(" ")[0];
  const { data } = useApi<any[]>(num ? `/documents?q=${encodeURIComponent(num)}` : null);
  const doc = data?.find((d) => d.doc_number === num);
  return doc ? <Link href={`/documents/${doc.id}`} className="font-medium text-brand-700 hover:underline">{inst.title}</Link> : <span className="font-medium">{inst.title}</span>;
}
