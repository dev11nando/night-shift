import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Action, type DeskData, type Filters, type JobRow, type View } from "./api";
import { Detail } from "./Detail";
import { day, safeUrl, snoozeOptions, STACKS } from "./format";
import { RunBar } from "./RunBar";

const VIEWS: [View, string][] = [
  ["fila", "Fila"],
  ["conferir", "Para conferir"],
  ["adiadas", "Adiadas"],
  ["aplicadas", "Aplicadas"],
  ["descartadas", "Descartadas"],
];
const EMPTY: Record<View, string> = {
  fila: "Nada na fila com esses filtros.",
  conferir: "Nenhuma vaga para conferir no site.",
  adiadas: "Nenhuma vaga adiada.",
  aplicadas: "Nenhuma candidatura marcada ainda.",
  descartadas: "Nenhuma vaga descartada.",
};
const DONE: Record<Action, string> = {
  applied: "Marcada como enviada",
  discard: "Descartada",
  snooze: "Adiada",
  undo: "De volta na fila",
};

interface Toast {
  text: string;
  undoId?: number;
}

export function Desk() {
  const client = useQueryClient();
  const [filters, setFilters] = useState<Filters>({ view: "fila", q: "", stack: "", order: "nota" });
  const [selected, setSelected] = useState<number | null>(null);
  const [opened, setOpened] = useState<number | null>(null);
  const [snoozing, setSnoozing] = useState(false);
  const [toast, setToast] = useState<Toast | null>(null);
  const search = useRef<HTMLInputElement>(null);

  const deskKey = ["desk", filters];
  const desk = useQuery({
    queryKey: deskKey,
    queryFn: () => api.desk(filters),
    placeholderData: keepPreviousData,
  });
  const jobs = desk.data?.jobs ?? [];
  // Sem escolha (ou com ela fora da lista), a primeira vaga fica aberta.
  const current = jobs.find((j) => j.id === selected) ?? jobs[0];
  const detail = useQuery({
    queryKey: ["job", current?.id],
    queryFn: () => api.job(current!.id),
    enabled: current !== undefined,
  });
  const pending = filters.view === "fila" || filters.view === "conferir";

  const show = useCallback((text: string, undoId?: number) => setToast({ text, undoId }), []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), toast.undoId ? 9000 : 5000);
    return () => clearTimeout(t);
  }, [toast]);

  const select = (id: number | null) => {
    setSelected(id);
    setSnoozing(false);
  };

  const decision = useMutation({
    mutationFn: (d: { job: JobRow; action: Action; until?: Date }) =>
      api.decide(d.job.id, d.action, d.until?.toISOString()),
    onMutate: async ({ job }) => {
      // A vaga sai da lista na hora e a vizinha assume; se falhar, a lista é recarregada.
      const i = jobs.findIndex((j) => j.id === job.id);
      if (i >= 0) select((jobs[i + 1] ?? jobs[i - 1])?.id ?? null);
      await client.cancelQueries({ queryKey: ["desk"] });
      client.setQueryData<DeskData>(
        deskKey,
        (old) => old && { ...old, jobs: old.jobs.filter((j) => j.id !== job.id) },
      );
    },
    onSuccess: (_, { job, action, until }) => {
      const when = until ? ` até ${day(until.toISOString())}` : "";
      show(`${DONE[action]}${when}: ${job.title}`, action === "undo" ? undefined : job.id);
      if (action === "undo" && filters.view === "fila") setSelected(job.id);
    },
    onError: (e, { job }) => {
      setSelected(job.id);
      show(`Não deu certo: ${e.message}`);
    },
    onSettled: (_d, _e, { job }) => {
      client.invalidateQueries({ queryKey: ["desk"] });
      client.invalidateQueries({ queryKey: ["job", job.id] });
    },
  });

  const undo = useMutation({
    mutationFn: (id: number) => api.decide(id, "undo"),
    onSuccess: (_, id) => {
      show(DONE.undo);
      setSelected(id);
    },
    onError: (e) => show(`Não deu certo: ${e.message}`),
    onSettled: () => {
      client.invalidateQueries({ queryKey: ["desk"] });
      client.invalidateQueries({ queryKey: ["job"] });
    },
  });

  const decide = (action: Action, until?: Date) => {
    if (current) decision.mutate({ job: current, action, until });
  };
  const apply = () => {
    // O detalhe pode ainda ser o da vaga anterior enquanto carrega.
    if (!detail.data || detail.data.id !== current?.id) return;
    const url = safeUrl(detail.data.url);
    if (!url) return show("O link desta vaga não é válido.");
    window.open(url, "_blank", "noopener");
    setOpened(current.id);
  };
  const move = (step: number) => {
    const i = jobs.findIndex((j) => j.id === current?.id);
    const next = jobs[i + step];
    if (next) select(next.id);
  };

  const onKey = (e: KeyboardEvent) => {
    const el = e.target as HTMLElement;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (el.closest("input, textarea, select")) {
      if (e.key === "Escape") el.blur();
      return;
    }
    const key = e.key.toLowerCase();
    if (key === "j" || key === "arrowdown") move(1);
    else if (key === "k" || key === "arrowup") move(-1);
    else if (key === "/") search.current?.focus();
    // Segurar a tecla não pode decidir várias vagas seguidas.
    else if (e.repeat) return;
    else if (key === "escape") setSnoozing(false);
    else if (key === "z" && toast?.undoId) undo.mutate(toast.undoId);
    else if (snoozing) {
      const option = snoozeOptions().find((o) => o.key === key);
      if (!option) return;
      decide("snooze", option.until);
    } else if (key === "1") apply();
    else if (pending && key === "e") decide("applied");
    else if (pending && key === "2") decide("discard");
    else if (pending && key === "h" && current) setSnoozing(true);
    else return;
    e.preventDefault();
  };
  const handler = useRef(onKey);
  useEffect(() => {
    handler.current = onKey;
  });
  useEffect(() => {
    const listen = (e: KeyboardEvent) => handler.current(e);
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  }, []);

  useEffect(() => {
    document.getElementById(`row-${current?.id}`)?.scrollIntoView?.({ block: "nearest" });
  }, [current?.id]);

  const counts = desk.data?.counts;
  return (
    <div className="shell">
      <header className="topbar">
        <a className="brand" href="/">
          night-shift
        </a>
        <nav aria-label="Principal">
          <a className="active" href="/app/" aria-current="page">
            Mesa
          </a>
          <a href="/">Hoje</a>
          <a href="/funil">Funil</a>
          <a href="/outreach">Outreach</a>
          <a href="/respostas">Respostas</a>
          <a href="/mercado">Mercado</a>
        </nav>
        <RunBar waiting={counts?.awaiting_score ?? 0} notify={show} />
      </header>

      <div className="cols">
        <aside className="list-pane">
          <div className="filters">
            <select
              aria-label="Lista"
              value={filters.view}
              onChange={(e) => {
                setFilters({ ...filters, view: e.target.value as View });
                select(null);
              }}
            >
              {VIEWS.map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                  {counts ? ` (${counts[key]})` : ""}
                </option>
              ))}
            </select>
            {(filters.view === "fila" || filters.view === "conferir") && (
              <input
                ref={search}
                type="search"
                placeholder="Buscar cargo ou empresa  /"
                aria-label="Buscar cargo ou empresa"
                value={filters.q}
                onChange={(e) => setFilters({ ...filters, q: e.target.value })}
              />
            )}
            {filters.view === "fila" && (
              <div className="pair">
                <select
                  aria-label="Tipo de vaga"
                  value={filters.stack}
                  onChange={(e) => setFilters({ ...filters, stack: e.target.value })}
                >
                  <option value="">Todas</option>
                  {Object.entries(STACKS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Ordem"
                  value={filters.order}
                  onChange={(e) => setFilters({ ...filters, order: e.target.value })}
                >
                  <option value="nota">Maior nota</option>
                  <option value="recentes">Mais recentes</option>
                  <option value="empresa">Empresa</option>
                </select>
              </div>
            )}
          </div>
          {desk.isError && <p className="notice bad">{desk.error.message}</p>}
          {desk.isPending && <p className="notice">Carregando…</p>}
          {desk.data && jobs.length === 0 && <p className="notice">{EMPTY[filters.view]}</p>}
          <ul className="rows">
            {jobs.map((j) => (
              <li key={j.id}>
                <button
                  id={`row-${j.id}`}
                  className="row"
                  aria-current={j.id === current?.id || undefined}
                  onClick={() => select(j.id)}
                >
                  <span className={`score ${scoreClass(j.score)}`}>{j.score ?? "–"}</span>
                  <span className="row-text">
                    <span className="row-title">{j.title}</span>
                    <span className="muted">
                      {j.company}
                      {j.snoozed_until && filters.view === "adiadas" && ` · volta ${day(j.snoozed_until)}`}
                      {j.closed && " · fechada"}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <main className="detail-pane">
          {current && detail.isError && <p className="notice bad">{detail.error.message}</p>}
          {current && detail.isPending && <p className="notice">Carregando…</p>}
          {current && detail.data && (
            <Detail
              key={detail.data.id}
              job={detail.data}
              pending={pending}
              opened={opened === detail.data.id}
              snoozing={snoozing}
              onApply={apply}
              onDecide={decide}
              onSnooze={() => setSnoozing(!snoozing)}
              notify={show}
            />
          )}
        </main>
      </div>

      <div className="toast-area" aria-live="polite">
        {toast && (
          <div className="toast">
            <span>{toast.text}</span>
            {toast.undoId && (
              <button onClick={() => undo.mutate(toast.undoId!)}>
                Desfazer <kbd>z</kbd>
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function scoreClass(score: number | null): string {
  if (score === null) return "none";
  return score >= 75 ? "high" : score >= 50 ? "mid" : "low";
}
