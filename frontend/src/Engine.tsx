import { useMutation, useQuery } from "@tanstack/react-query";
import { api, type Engine as EngineData } from "./api";
import type { Notify } from "./App";
import { scoreClass } from "./Desk";
import { dateTime } from "./format";

const RESULT: Record<string, string> = {
  running: "Rodando",
  success: "Concluída",
  failed: "Falhou",
  stopped: "Parada por você",
};

interface Props {
  notify: Notify;
  onOff: (report: string[]) => void;
}

export function Engine(props: Props) {
  return (
    <main className="page">
      <Runs />
      <System {...props} />
    </main>
  );
}

function System({ notify, onOff }: Props) {
  const system = useQuery({ queryKey: ["system"], queryFn: api.system });
  const off = useMutation({
    mutationFn: api.turnOff,
    onSuccess: (r) => onOff(r.report),
    onError: (e) => notify(`Não desliguei: ${e.message}`),
  });
  if (!system.data?.schedule && !system.data?.can_turn_off) return null;
  return (
    <>
      <h2>Sistema</h2>
      {system.data.schedule && <p>Busca automática: {system.data.schedule}</p>}
      {system.data.can_turn_off && (
        <button
          className="danger"
          disabled={off.isPending}
          onClick={() =>
            window.confirm(
              "Desligar o night-shift? Para a busca em andamento, desliga a busca automática e fecha este painel.",
            ) && off.mutate()
          }
        >
          {off.isPending ? "Desligando…" : "Desligar tudo"}
        </button>
      )}
    </>
  );
}

function Runs() {
  const query = useQuery({
    queryKey: ["engine"],
    queryFn: api.engine,
    refetchInterval: (q) => (q.state.data?.running ? 2000 : 15_000),
  });
  if (query.isPending) return <p className="notice">Carregando…</p>;
  if (query.isError) return <p className="notice bad">{query.error.message}</p>;
  const e = query.data;
  if (!e.history.length) return <p className="notice">Nenhuma busca ainda. Use “Buscar vagas” no topo.</p>;
  return (
    <>
      <h1>{e.running ? "Buscando agora" : "Última busca"}</h1>
      <p className="muted">
        {e.running ? `Rodando há ${e.elapsed}` : `${dateTime(e.history[0]!.started_at)}, durou ${e.elapsed}`}
        {e.remaining && `, até ${e.remaining} restantes para dar notas`}
      </p>
      <ol className="stages">
        {e.stages.map((s) => (
          <li key={s.label} className={s.state} aria-current={s.state === "active" ? "step" : undefined}>
            {s.label}
            <span className="sr-only">{{ done: " (feita)", active: " (agora)", todo: " (não rodou)" }[s.state]}</span>
          </li>
        ))}
      </ol>
      {e.running && e.item && <p>{e.item}</p>}

      {e.recent.length > 0 && (
        <>
          <h2>Notas desta busca</h2>
          <ul className="plain">
            {e.recent.map((j) => (
              <li key={j.id}>
                <span className={`score ${scoreClass(j.score)}`}>{j.score ?? "–"}</span>
                <a href={`#/vaga/${j.id}`}>{j.title}</a>
                <span className="muted">{j.company}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {e.log.length > 0 && (
        <details open={e.running}>
          <summary>Registro</summary>
          <pre className="log">{e.log.join("\n")}</pre>
        </details>
      )}

      <h2>Histórico</h2>
      <ul className="plain">
        {e.history.map((r) => (
          <Run key={r.id} run={r} />
        ))}
      </ul>
    </>
  );
}

function Run({ run }: { run: EngineData["history"][number] }) {
  const numbers = Object.entries(run.counters)
    .map(([label, n]) => `${n} ${label}`)
    .join(", ");
  return (
    <li className="run">
      <span>{dateTime(run.started_at)}</span>
      <span className={run.status === "failed" ? "bad" : ""}>{RESULT[run.status] ?? run.status}</span>
      <span className="muted">{numbers || "nada novo"}</span>
      {run.errors.length > 0 && (
        <details>
          <summary>
            {run.errors.length} {run.errors.length > 1 ? "erros" : "erro"}
          </summary>
          <ul>
            {run.errors.map((e, i) => (
              <li key={i}>{e}</li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}
