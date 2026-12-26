import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { Board } from "./Board";
import { Companies } from "./Companies";
import { CvEditor } from "./CvEditor";
import { Desk } from "./Desk";
import { Engine } from "./Engine";
import { Interview } from "./Interview";
import { useKeys } from "./keys";
import { Market } from "./Market";
import { Messages } from "./Messages";
import { Profile } from "./Profile";
import { RunBar } from "./RunBar";

/** `undo` faz o aviso ganhar o botão Desfazer (tecla z). */
export type Notify = (text: string, undo?: () => void) => void;

function useHash(): string {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const update = () => setHash(location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return hash.replace(/^#\/?/, "");
}

const TITLES: Record<string, string> = {
  "": "Mesa",
  candidaturas: "Candidaturas",
  empresas: "Empresas",
  mensagens: "Mensagens",
  perfil: "Meu perfil",
  mercado: "Mercado",
  motor: "Motor",
};

export function App() {
  const [off, setOff] = useState<string[] | null>(null);
  return off ? <TurnedOff report={off} /> : <Shell onOff={setOff} />;
}

function TurnedOff({ report }: { report: string[] }) {
  return (
    <main className="page">
      <h1>night-shift desligado</h1>
      <ul>
        {report.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      <p>
        Este painel também fechou. Para abrir de novo: <code>uv run night-shift serve --open</code>
      </p>
    </main>
  );
}

function Shell({ onOff }: { onOff: (report: string[]) => void }) {
  const [page = "", id, extra] = useHash().split("/");
  const [toast, setToast] = useState<{ text: string; undo?: () => void } | null>(null);
  const notify = useCallback<Notify>((text, undo) => setToast({ text, undo }), []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), toast.undo ? 9000 : 5000);
    return () => clearTimeout(t);
  }, [toast]);

  const undo = () => {
    toast?.undo?.();
    setToast(null);
  };
  useKeys((key) => {
    if (key !== "z" || !toast?.undo) return false;
    undo();
    return true;
  });

  // O material de entrevista é uma página dentro de Candidaturas.
  const known = page === "entrevista" ? "candidaturas" : page in TITLES ? page : "";
  useEffect(() => {
    document.title = `${TITLES[known]} · night-shift`;
  }, [known]);
  const linkedJob = page === "vaga" && id ? Number(id) : null;
  // O que espera por você, ao lado do nome da tela.
  const pending = useQuery({ queryKey: ["pending"], queryFn: api.pending, refetchInterval: 60_000 });
  const badges: Record<string, [number | undefined, string]> = {
    candidaturas: [pending.data?.applications, "pedem sua ação"],
    mensagens: [pending.data?.messages, "prontas para enviar"],
  };
  return (
    <div className="shell">
      <header className="topbar">
        <a className="brand" href="#/">
          night-shift
        </a>
        <nav aria-label="Principal">
          {Object.entries(TITLES).map(([to, label]) => {
            const [count, what] = badges[to] ?? [];
            return (
              <a key={to} href={`#/${to}`} className={to === known ? "active" : ""} aria-current={to === known ? "page" : undefined}>
                {label}
                {!!count && (
                  <span className="badge" title={`${count} ${what}`}>
                    {count}
                  </span>
                )}
              </a>
            );
          })}
        </nav>
        <RunBar notify={notify} />
      </header>

      {page === "entrevista" && id ? (
        <Interview key={id} jobId={Number(id)} notify={notify} />
      ) : known === "candidaturas" ? (
        <Board notify={notify} open={id ? Number(id) : null} />
      ) : known === "empresas" ? (
        <Companies selected={id ? Number(id) : null} />
      ) : known === "perfil" && id === "cv" && extra ? (
        <CvEditor key={extra} name={extra} notify={notify} />
      ) : known === "perfil" ? (
        <Profile notify={notify} />
      ) : known === "mensagens" ? (
        <Messages key={`${id}/${extra}`} notify={notify} startView={id} startId={extra ? Number(extra) : null} />
      ) : known === "motor" ? (
        <Engine notify={notify} onOff={onOff} />
      ) : known === "mercado" ? (
        <Market />
      ) : (
        <Desk key={linkedJob ?? "mesa"} notify={notify} open={linkedJob} />
      )}

      <div className="toast-area" aria-live="polite">
        {toast && (
          <div className="toast">
            <span>{toast.text}</span>
            {toast.undo && (
              <button onClick={undo}>
                Desfazer <kbd>z</kbd>
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
