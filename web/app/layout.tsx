import type { Metadata } from "next";
import localFont from "next/font/local";
import type { ReactNode } from "react";
import { LanguageProvider } from "@/lib/i18n";
import "./globals.css";

// Only the Latin characters, which Portuguese also needs: other scripts use the system fonts.
const mono = localFont({
  src: [
    { path: "./fonts/jetbrains-mono-latin-400-normal.woff2", weight: "400" },
    { path: "./fonts/jetbrains-mono-latin-700-normal.woff2", weight: "700" },
  ],
  variable: "--font-mono",
  fallback: ["Cascadia Mono", "Consolas", "SF Mono", "Menlo", "monospace"],
});
const sans = localFont({
  src: "./fonts/inter-latin-wght-normal.woff2",
  weight: "100 900",
  variable: "--font-sans",
  fallback: ["Segoe UI", "system-ui", "-apple-system", "sans-serif"],
});

export const metadata: Metadata = {
  title: "DevLens",
  description: "Static engineering analysis for code repositories",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${mono.variable} ${sans.variable}`}>
      <body>
        <LanguageProvider>{children}</LanguageProvider>
      </body>
    </html>
  );
}
