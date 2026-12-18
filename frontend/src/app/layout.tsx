import type { Metadata } from "next";
import "./globals.css";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "ArthaDesk — Personal Indian Market & Quant Trading Intelligence",
  description:
    "Private NSE/BSE intraday trading intelligence, 15m ORB engine, read-only Groww portfolio monitor, independent paper simulator, market replay, and backtesting platform.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <body className="font-sans antialiased min-h-screen">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
