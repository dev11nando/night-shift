import type { JobRow } from "./api";

export const STACKS: Record<string, string> = { python: "Python", ia: "IA", java: "Java" };

export const LEVELS: Record<string, string> = { junior: "Júnior", pleno: "Pleno", senior: "Sênior" };

export const money = (v: number) => `R$ ${v.toLocaleString("pt-BR")}`;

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

const DAY = 86_400_000;

/** "2026-12-28" é um dia do seu calendário, não um instante em UTC. */
export function localDate(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y!, m! - 1, d!);
}

const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());

export const daysSince = (iso: string, now = new Date()) =>
  Math.max(0, Math.round((midnight(now).getTime() - midnight(new Date(iso)).getTime()) / DAY));

export function ago(iso: string, now = new Date()): string {
  const n = daysSince(iso, now);
  return n === 0 ? "hoje" : n === 1 ? "ontem" : `há ${n} dias`;
}

/** Prazo em palavras, e se já é hora. */
export function due(on: string, now = new Date()): { text: string; now: boolean } {
  const n = Math.round((localDate(on).getTime() - midnight(now).getTime()) / DAY);
  if (n === 0) return { text: "hoje", now: true };
  if (n === 1) return { text: "amanhã", now: false };
  if (n < 0) return { text: n === -1 ? "venceu ontem" : `venceu há ${-n} dias`, now: true };
  return { text: day(localDate(on).toISOString()), now: false };
}

export const STATUS: Record<string, string> = {
  queued: "Na fila",
  applied_manual: "Aplicada",
  auto_applied: "Aplicada (night-shift)",
  replied: "Resposta",
  interview: "Entrevista",
  offer: "Proposta",
  rejected: "Recusada",
  discarded: "Descartada",
  draft: "Rascunho",
  sent: "Enviada",
};

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
