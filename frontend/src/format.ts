import type { JobRow } from "./api";

export const STACKS: Record<string, string> = { python: "Python", ia: "IA", java: "Java" };

const money = (v: number) => `R$ ${v.toLocaleString("pt-BR")}`;

export function salary(job: Pick<JobRow, "salary_min" | "salary_max">): string | null {
  const { salary_min: lo, salary_max: hi } = job;
  if (lo && hi && lo !== hi) return `${money(lo)} a ${money(hi)}`;
  const one = lo ?? hi;
  return one ? money(one) : null;
}

export const day = (iso: string) =>
  new Date(iso).toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit" });

/** O link vem de fora: só abre http(s), nunca `javascript:`. */
export function safeUrl(url: string): string | null {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch {
    return null;
  }
}

export interface SnoozeOption {
  key: string;
  label: string;
  until: Date;
}

/** Sempre às 8h do seu horário, para a vaga já estar na fila quando o dia começa. */
export function snoozeOptions(now = new Date()): SnoozeOption[] {
  const at = (days: number) =>
    new Date(now.getFullYear(), now.getMonth(), now.getDate() + days, 8, 0, 0, 0);
  const toMonday = (8 - now.getDay()) % 7 || 7;
  return [
    { key: "a", label: "Amanhã", until: at(1) },
    { key: "s", label: "Segunda", until: at(toMonday) },
    { key: "q", label: "Em 15 dias", until: at(15) },
  ];
}
