import { Shell } from "@/components/shell";
import { MeProvider } from "@/lib/hooks";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <MeProvider>
      <Shell>{children}</Shell>
    </MeProvider>
  );
}
