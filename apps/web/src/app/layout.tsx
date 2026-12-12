import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { THEME_BOOT_SCRIPT } from "@/lib/theme";

export const metadata: Metadata = { title: "Marketing OS" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    // The boot script sets the theme class on <html> before React hydrates, hence suppressHydrationWarning.
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
