/** Light / dark theme. The choice is kept in this browser only; "system" follows the OS setting. */

export type ThemeChoice = "light" | "dark" | "system";
export const THEME_KEY = "mos-theme";
export const THEME_CHOICES: ThemeChoice[] = ["light", "dark", "system"];

export function parseChoice(v: string | null | undefined): ThemeChoice {
  return v === "light" || v === "dark" ? v : "system";
}

export function resolveTheme(choice: ThemeChoice, systemDark: boolean): "light" | "dark" {
  return choice === "system" ? (systemDark ? "dark" : "light") : choice;
}

/** Next choice when the switcher is clicked: light → dark → system → light. */
export function nextChoice(c: ThemeChoice): ThemeChoice {
  return THEME_CHOICES[(THEME_CHOICES.indexOf(c) + 1) % THEME_CHOICES.length];
}

/**
 * Runs before the page paints (inline in <head>) so a dark-mode user never sees a white flash.
 * Kept as a plain string: it can't import anything.
 */
export const THEME_BOOT_SCRIPT = `(function(){try{var c=localStorage.getItem(${JSON.stringify(THEME_KEY)});var d=c==="dark"||(c!=="light"&&window.matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.classList.toggle("dark",d);}catch(e){}})();`;
