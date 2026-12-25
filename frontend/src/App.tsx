import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Board } from "./Board";
import { Companies } from "./Companies";
import { CvEditor } from "./CvEditor";
import { Desk } from "./Desk";
import { Engine } from "./Engine";
import { useKeys } from "./keys";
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
  motor: "Motor",
};

export function App() {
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

  const known = page in TITLES ? page : "";
  useEffect(() => {
    document.title = `${TITLES[known]} · night-shift`;
  }, [known]);
  const linkedJob = page === "vaga" && id ? Number(id) : null;
  const link = (to: string, label: ReactNode) => (
    <a key={to} href={`#/${to}`} className={to === known ? "active" : ""} aria-current={to === known ? "page" : undefined}>
      {label}
    </a>
  );
  return (
    <div className="shell">
      <header className="topbar">
        <a className="brand" href="#/">
          night-shift
        </a>
        <nav aria-label="Principal">
          {Object.entries(TITLES).map(([to, label]) => link(to, label))}
          <a href="/mercado">Mercado</a>
          <a href="/">Painel antigo</a>
        </nav>
        <RunBar notify={notify} />
      </header>

      {known === "candidaturas" ? (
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
        <Engine />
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
