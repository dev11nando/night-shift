import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Notify } from "./App";

interface Props {
  notify: Notify;
}

const START_WAIT = 40_000;

export function RunBar({ notify }: Props) {
  const client = useQueryClient();
  // Depois de "Buscar", a tarefa leva alguns segundos para criar a execução.
  const [startedFrom, setStartedFrom] = useState<{ id: number; at: number } | null>(null);
  const run = useQuery({
    queryKey: ["run"],
    queryFn: api.run,
    refetchInterval: (q) => (q.state.data?.running || startedFrom ? 2000 : 30_000),
  });
  const running = run.data?.running ?? false;
  const waiting = run.data?.awaiting_score ?? 0;
  const wasRunning = useRef(false);

  useEffect(() => {
    if (!run.data) return;
    if (startedFrom && (run.data.id ?? 0) > startedFrom.id) setStartedFrom(null);
    else if (startedFrom && Date.now() - startedFrom.at > START_WAIT) {
      setStartedFrom(null);
      notify("A busca não começou. Veja o motivo em Ao vivo.");
    }
    if (wasRunning.current && !running) {
      const scored = run.data.counters["com nota"] ?? 0;
      notify(run.data.status === "failed" ? "A busca falhou. Veja Ao vivo." : `Busca concluída: ${scored} com nota`);
      client.invalidateQueries({ queryKey: ["desk"] });
    }
    wasRunning.current = running;
  }, [run.data, run.dataUpdatedAt, running, startedFrom, client, notify]);

  const start = useMutation({
    mutationFn: api.startRun,
    onSuccess: (r) => {
      setStartedFrom({ id: run.data?.id ?? 0, at: Date.now() });
      notify(r.message);
    },
    onError: (e) => notify(e.message),
  });
  const stop = useMutation({
    mutationFn: api.stopRun,
    onSuccess: (r) => notify(r.message),
    onError: (e) => notify(e.message),
  });

  if (running || startedFrom) {
    return (
      <div className="runbar">
        <a href="/ao-vivo" className="run-now">
          {running ? `${run.data?.stage ?? "Preparando"}${run.data?.item ? `: ${run.data.item}` : ""}` : "Iniciando a busca…"}
        </a>
        {running && run.data?.can_stop && <button onClick={() => stop.mutate()}>Parar</button>}
      </div>
    );
  }
  return (
    <div className="runbar">
      {waiting > 0 && <span className="muted">{waiting} esperando nota</span>}
      {run.data?.can_start && (
        <button
          disabled={start.isPending}
          onClick={() =>
            window.confirm(
              "Buscar vagas agora? Coleta, dá nota e escreve cartas e e-mails. Usa o limite do seu plano Claude.",
            ) && start.mutate()
          }
        >
          Buscar vagas
        </button>
      )}
    </div>
  );
}
