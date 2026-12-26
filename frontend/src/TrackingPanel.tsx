import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type BoardData, type Stage, type Tracking } from "./api";
import type { Notify } from "./App";
import { Contacts } from "./Contacts";
import { day, safeUrl, STATUS } from "./format";

interface Props {
  jobId: number;
  columns: BoardData["columns"];
  onMove: (from: Stage, to: Stage) => void;
  onClose: () => void;
  notify: Notify;
}

export function TrackingPanel({ jobId, columns, onMove, onClose, notify }: Props) {
  const client = useQueryClient();
  const [note, setNote] = useState("");
  const query = useQuery({ queryKey: ["tracking", jobId], queryFn: () => api.tracking(jobId) });
  const change = useMutation({
    mutationFn: (work: () => Promise<Tracking>) => work(),
    onSuccess: (data) => {
      client.setQueryData(["tracking", jobId], data);
      client.invalidateQueries({ queryKey: ["board"] });
      client.invalidateQueries({ queryKey: ["pending"] });
    },
    onError: (e) => notify(`Não salvei: ${e.message}`),
  });

  const t = query.data;
  // Eventos e anotações numa linha do tempo só, o mais novo em cima.
  const timeline = t
    ? [
        ...t.events.map((e) => ({ at: e.at, text: STATUS[e.status] ?? e.status, id: null as number | null })),
        ...t.notes.map((n) => ({ at: n.at, text: n.text, id: n.id })),
      ].sort((a, b) => b.at.localeCompare(a.at))
    : [];
  const url = t && safeUrl(t.url);
  return (
    <aside className="side" aria-label="Candidatura">
      <button className="close small" onClick={onClose}>
        Fechar <kbd>Esc</kbd>
      </button>
      {query.isPending && <p className="notice">Carregando…</p>}
      {query.isError && <p className="notice bad">{query.error.message}</p>}
      {t && (
        <>
          <h1>{t.title}</h1>
          <p className="company">
            {t.company_id ? <a href={`#/empresas/${t.company_id}`}>{t.company}</a> : t.company}
          </p>
          {t.closed && <p className="muted">A vaga saiu do ar. Sua candidatura pode seguir valendo.</p>}
          <p className="links">
            <a href={`#/entrevista/${jobId}`}>Preparar entrevista</a>
            {url && (
              <a href={url} target="_blank" rel="noopener">
                Abrir vaga
              </a>
            )}
          </p>

          <label className="field">
            Etapa
            <select value={t.stage} onChange={(e) => onMove(t.stage, e.target.value as Stage)}>
              {columns.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>

          <NextAction key={`${t.next_action}-${t.next_action_on}`} tracking={t} busy={change.isPending}
            save={(text, on) => change.mutate(() => api.setNext(jobId, text, on))} />

          <Contacts company={t.company} />

          <h2>Histórico</h2>
          <form
            className="note-form"
            onSubmit={(e) => {
              e.preventDefault();
              if (!note.trim()) return;
              change.mutate(() => api.addNote(jobId, note.trim()), { onSuccess: () => setNote("") });
            }}
          >
            <textarea
              aria-label="Nova anotação"
              placeholder="Ex.: falei com a recrutadora"
              rows={2}
              maxLength={2000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
            <button disabled={change.isPending}>Anotar</button>
          </form>
          <ol className="timeline">
            {timeline.map((item, i) => (
              <li key={`${item.at}-${i}`}>
                <span className="muted">{day(item.at)}</span>
                <span className="note-text">{item.text}</span>
                {item.id !== null && (
                  <button
                    className="small"
                    aria-label={`Apagar anotação: ${item.text.slice(0, 40)}`}
                    onClick={() =>
                      window.confirm("Apagar esta anotação? Não dá para desfazer.") &&
                      change.mutate(() => api.deleteNote(jobId, item.id!))
                    }
                  >
                    Apagar
                  </button>
                )}
              </li>
            ))}
          </ol>
        </>
      )}
    </aside>
  );
}

interface NextProps {
  tracking: Tracking;
  busy: boolean;
  save: (text: string, on: string | null) => void;
}

function NextAction({ tracking, busy, save }: NextProps) {
  const [text, setText] = useState(tracking.next_action ?? "");
  const [on, setOn] = useState(tracking.next_action_on ?? "");
  const changed = text.trim() !== (tracking.next_action ?? "") || on !== (tracking.next_action_on ?? "");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save(text.trim(), on || null);
      }}
    >
      <label className="field">
        Próxima ação
        <input value={text} maxLength={200} placeholder="Ex.: mandar o teste" onChange={(e) => setText(e.target.value)} />
      </label>
      <label className="field">
        Até
        <input type="date" value={on} onChange={(e) => setOn(e.target.value)} />
      </label>
      <div className="buttons">
        {changed && <button className="primary" disabled={busy}>Salvar</button>}
        {tracking.next_action && (
          <button type="button" disabled={busy} onClick={() => save("", null)}>
            Concluída
          </button>
        )}
      </div>
    </form>
  );
}
