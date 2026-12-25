// Espelha os modelos de src/night_shift/web/api.py.
export type View = "fila" | "conferir" | "adiadas" | "aplicadas" | "descartadas";
export type Action = "applied" | "discard" | "snooze" | "undo";

export interface JobRow {
  id: number;
  title: string;
  company: string;
  source: string;
  stack: string | null;
  level: string | null;
  work_model: string | null;
  contract: string | null;
  location: string | null;
  salary_min: number | null;
  salary_max: number | null;
  score: number | null;
  alerts: number;
  status: string;
  snoozed_until: string | null;
  closed: boolean;
}

export interface JobDetail extends JobRow {
  url: string;
  rationale: string | null;
  red_flags: string[];
  description: string;
  letter: string | null;
  cv_name: string | null;
  has_form: boolean;
  applied_at: string | null;
}

export type Counts = Record<View | "awaiting_score", number>;

export interface DeskData {
  jobs: JobRow[];
  counts: Counts;
}

export interface FormRow {
  label: string;
  required: boolean;
  kind: "ok" | "missing" | "sensitive" | "file";
  value: string | null;
  options: string[] | null;
  key: string;
  topic: string | null;
}

export interface RunState {
  id: number | null;
  running: boolean;
  stage: string | null;
  item: string | null;
  status: string | null;
  counters: Record<string, number>;
  errors: string[];
  finished_at: string | null;
  can_start: boolean;
  can_stop: boolean;
}

export interface Filters {
  view: View;
  q: string;
  stack: string;
  order: string;
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const init: RequestInit =
    body === undefined
      ? {}
      : {
          method: "POST",
          // Termina de gravar mesmo se você trocar de página logo depois da tecla.
          keepalive: true,
          headers: { "Content-Type": "application/json", "X-Night-Shift": "1" },
          body: JSON.stringify(body),
        };
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new Error("O painel não respondeu. Ele ainda está aberto no terminal?");
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : `erro ${res.status} no painel`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  desk: (f: Filters) => call<DeskData>(`/desk?${new URLSearchParams({ ...f })}`),
  job: (id: number) => call<JobDetail>(`/jobs/${id}`),
  form: (id: number) => call<FormRow[]>(`/jobs/${id}/form`),
  decide: (id: number, action: Action, until?: string) =>
    call<Counts>(`/jobs/${id}/decision`, { action, until: until ?? null }),
  answer: (row: FormRow, value: string) =>
    call<{ message: string }>("/answers", {
      key: row.key,
      label: row.label,
      topic: row.topic ?? "",
      value,
    }),
  run: () => call<RunState>("/run"),
  startRun: () => call<{ message: string }>("/run/start", {}),
  stopRun: () => call<{ message: string }>("/run/stop", {}),
};
