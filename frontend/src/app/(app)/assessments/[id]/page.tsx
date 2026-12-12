"use client";
import Link from "next/link";
import { use, useEffect, useState } from "react";
import { Calculator, Save } from "lucide-react";
import { api, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { WorkflowPanel } from "@/components/gxp";
import { Badge, Button, Card, CardBody, CardHeader, ErrorNote, Field, PageHeader, Spinner, Textarea } from "@/components/ui";

export default function AssessmentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useMe();
  const { data: a, error, reload } = useApi<any>(`/assessments/${id}`);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [rationale, setRationale] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { if (a) { setAnswers(a.answers ?? {}); setRationale(a.rationale ?? ""); } }, [a?.version]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <ErrorNote error={error} />;
  if (!a) return <Spinner />;
  const draft = a.status === "draft" && can("assessment.write");
  const tpl = a.template_snapshot;
  const cats: Record<string, any[]> = {};
  tpl.questions.forEach((q: any) => (cats[q.category] ??= []).push(q));

  async function save(evaluate: boolean) {
    setMsg(null);
    try {
      await api.patch(`/assessments/${id}`, { answers, rationale, expected_version: a.version });
      if (evaluate) await api.post(`/assessments/${id}/evaluate`);
      setMsg(evaluate ? "Answers saved and evaluated with the template's scoring rules." : "Saved.");
      reload();
    } catch (e: any) { setMsg(e.message); }
  }
  const r = a.result ?? {};
  return (
    <div className="space-y-4">
      <PageHeader crumbs={<Link href="/assessments" className="hover:underline">GxP assessments</Link>} title={<>{a.title} <span className="text-base font-normal text-slate-400">{a.assessment_code}</span></>}
        subtitle={<span className="flex items-center gap-2">{a.system && <Link className="text-brand-700 hover:underline" href={`/systems/${a.system_id}`}>{a.system.system_code} {a.system.name}</Link>} · {tpl.name} v{tpl.template_version} <Badge>{a.status}</Badge></span>}
        actions={draft && <><Button variant="outline" onClick={() => save(false)}><Save size={14} /> Save</Button><Button onClick={() => save(true)}><Calculator size={14} /> Save & evaluate</Button></>} />
      {msg && <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm">{msg}</div>}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {Object.entries(cats).map(([cat, qs]) => (
            <Card key={cat}>
              <CardHeader title={cat} />
              <CardBody className="space-y-4">
                {qs.map((q) => (
                  <fieldset key={q.key} disabled={!draft}>
                    <legend className="mb-1.5 text-sm">{q.text}</legend>
                    <div className="flex flex-wrap gap-2">
                      {q.options.map((o: any) => (
                        <label key={o.value} className={`cursor-pointer rounded-md border px-3 py-1 text-xs ${answers[q.key] === o.value ? "border-brand-600 bg-brand-50 font-medium text-brand-700" : "border-slate-300 bg-white"}`}>
                          <input type="radio" className="sr-only" name={q.key} checked={answers[q.key] === o.value} onChange={() => setAnswers({ ...answers, [q.key]: o.value })} />
                          {o.label}
                        </label>
                      ))}
                    </div>
                  </fieldset>
                ))}
              </CardBody>
            </Card>
          ))}
          <Card><CardHeader title="Rationale" /><CardBody><Field label="Justification for the classification"><Textarea rows={4} disabled={!draft} value={rationale} onChange={(e) => setRationale(e.target.value)} /></Field></CardBody></Card>
        </div>
        <div className="space-y-4">
          <Card>
            <CardHeader title="Evaluation result" description="Derived from configured rules – not hardcoded." />
            <CardBody>
              {!a.result || !Object.keys(a.result).length ? <p className="text-sm text-slate-500">Not yet evaluated.</p> : (
                <dl className="space-y-2 text-sm">
                  <div className="flex justify-between"><dt className="text-slate-500">GxP relevant</dt><dd className="font-medium">{r.gxp_relevant ? "Yes" : "No"}</dd></div>
                  <div className="flex justify-between"><dt className="text-slate-500">Impact type</dt><dd>{label(r.impact_type)}</dd></div>
                  <div className="flex justify-between"><dt className="text-slate-500">Score</dt><dd className="tabular-nums">{r.score}</dd></div>
                  <div className="flex justify-between"><dt className="text-slate-500">Criticality</dt><dd className="font-medium">{label(r.criticality)}</dd></div>
                  <div className="flex justify-between"><dt className="text-slate-500">Patient safety</dt><dd>{label(r.patient_safety_impact)}</dd></div>
                  <div className="flex justify-between"><dt className="text-slate-500">Product quality</dt><dd>{label(r.product_quality_impact)}</dd></div>
                  <div className="flex justify-between"><dt className="text-slate-500">Data integrity</dt><dd>{label(r.data_integrity_impact)}</dd></div>
                  <div className="flex justify-between"><dt className="text-slate-500">Part 11 / Annex 11 ER</dt><dd>{r.has_electronic_records ? "Applicable" : "No"}</dd></div>
                  <div className="flex justify-between"><dt className="text-slate-500">Electronic signatures</dt><dd>{r.has_electronic_signatures ? "Applicable" : "No"}</dd></div>
                  <div className="border-t border-slate-100 pt-2"><dt className="text-xs text-slate-500">Recommended approach</dt><dd className="text-sm">{r.recommended_approach}</dd></div>
                </dl>
              )}
              <p className="mt-3 text-[11px] text-slate-500">On approval, the system&apos;s inventory classification is updated from this result (audit-trailed).</p>
            </CardBody>
          </Card>
          <WorkflowPanel entityType="gxp_assessment" entityId={id} canSubmit={draft && !!a.result && Object.keys(a.result).length > 0} onChange={reload} />
        </div>
      </div>
    </div>
  );
}
