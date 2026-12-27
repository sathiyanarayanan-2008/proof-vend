import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Space_Grotesk } from "next/font/google";
import { AuthProvider } from "@/components/AuthProvider";
import { Navbar } from "@/components/Navbar";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const display = Space_Grotesk({ subsets: ["latin"], variable: "--font-display" });
const mono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono" });

export const metadata: Metadata = {
  title: "ProofVend 2.0 — Pay Only For What You Actually Receive",
  description:
    "IoT Smart Water Vending Platform with ESP32 flow metering, Smart QR Access, transparent billing, and Supabase Auth.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${display.variable} ${mono.variable} dark`}>
      <body className="font-sans antialiased">
        <AuthProvider>
          <Navbar />
          <main className="mx-auto min-h-[calc(100vh-9rem)] max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
            {children}
          </main>
          <footer className="border-t border-white/[0.08] bg-[#030712]/70 py-8 text-xs text-slate-400">
            <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-4 sm:flex-row sm:px-6 lg:px-8">
              <div>
                <span className="font-display font-bold text-white">
                  PROOF<span className="text-cyan-300">VEND</span> 2.0
                </span>{" "}
                · Pay Only For What You Actually Receive.
              </div>
              <div className="text-center text-[11px] text-slate-500 sm:text-right">
                Phase 3 Customer App & Smart QR Access · Payment capture & physical pump dispensing activate in later phases.
              </div>
            </div>
          </footer>
        </AuthProvider>
      </body>
    </html>
  );
}
