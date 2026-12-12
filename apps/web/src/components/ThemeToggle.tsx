"use client";

import { useEffect, useState } from "react";
import { nextChoice, parseChoice, resolveTheme, THEME_KEY, type ThemeChoice } from "@/lib/theme";

const LABEL: Record<ThemeChoice, string> = { light: "Light", dark: "Dark", system: "System" };
const ICON: Record<ThemeChoice, string> = { light: "☀", dark: "☾", system: "◐" };

function apply(choice: ThemeChoice) {
  const dark = resolveTheme(choice, window.matchMedia("(prefers-color-scheme: dark)").matches) === "dark";
  document.documentElement.classList.toggle("dark", dark);
}

/** Switches between light, dark and the OS setting; remembered in this browser. */
export function ThemeToggle() {
  const [choice, setChoice] = useState<ThemeChoice | null>(null);

  useEffect(() => {
    const saved = parseChoice(localStorage.getItem(THEME_KEY));
    // Reading localStorage must wait until after hydration, so this one sync is deliberate.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setChoice(saved);
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => apply(parseChoice(localStorage.getItem(THEME_KEY)));
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const current = choice ?? "system";
  const next = nextChoice(current);
  return (
    <button type="button" aria-label={`Theme: ${LABEL[current]}. Switch to ${LABEL[next]}`} title={`Theme: ${LABEL[current]} (click for ${LABEL[next]})`}
      onClick={() => {
        localStorage.setItem(THEME_KEY, next);
        setChoice(next);
        apply(next);
      }}
      className="inline-flex items-center gap-1.5 rounded border border-slate-300 px-2 py-1 text-sm text-slate-600 hover:bg-slate-100">
      <span aria-hidden>{ICON[current]}</span>
      <span>{LABEL[current]}</span>
    </button>
  );
}
