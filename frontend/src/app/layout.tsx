import type { Metadata, Viewport } from "next";
import { Anek_Devanagari, Anek_Latin, JetBrains_Mono } from "next/font/google";
import { DEFAULT_BRAND } from "@/lib/brand";
import "./globals.css";

const sans = Anek_Latin({ subsets: ["latin"], axes: ["wdth"], variable: "--font-sans", display: "swap" });
// Same type family for Devanagari, so Hindi questions match the interface.
const deva = Anek_Devanagari({ subsets: ["devanagari"], variable: "--font-deva", display: "swap", preload: false });
const mono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono", display: "swap", preload: false });

export const metadata: Metadata = {
  title: { default: DEFAULT_BRAND.name, template: `%s | ${DEFAULT_BRAND.name}` },
  description: "Ask questions about your data and see how every answer was worked out.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f6f6f4" },
    { media: "(prefers-color-scheme: dark)", color: "#181816" },
  ],
};

// Runs before first paint so a saved dark theme never flashes light.
const themeScript = `try{var t=localStorage.getItem("analyst-theme");if(t!=="light"&&t!=="dark")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${deva.variable} ${mono.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
