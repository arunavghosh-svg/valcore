import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "VALCORE – GxP Validation Lifecycle Management",
  description: "Intelligent Validation. Continuous Assurance. Trusted Compliance.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
