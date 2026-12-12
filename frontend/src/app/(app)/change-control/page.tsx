import { NotImplemented } from "@/components/gxp";
export default function Page() {
  return <NotImplemented title="Change control" phase="Phase 3" planned={[
    "Change requests with change classification (minor / major / emergency)",
    "Impact assessment across systems, requirements, risks, tests and documents using the trace graph",
    "Validation impact & regression test selection; revalidation trigger on the system record",
    "Configurable approval workflow with e-signatures (reusing the workflow engine)",
    "Implementation verification and closure",
  ]} />;
}
