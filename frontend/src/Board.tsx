import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type BoardCard, type BoardData, type Stage } from "./api";
import type { Notify } from "./App";
import { ago, daysSince, due } from "./format";
import { useKeys } from "./keys";
import { TrackingPanel } from "./TrackingPanel";

const FOLLOW_UP_DAYS = 7;

interface Props {
  notify: Notify;
  open: number | null;
}

export function Board({ notify, open }: Props) {
  const client = useQueryClient();
  const [dragging, setDragging] = useState<{ id: number; from: Stage } | null>(null);
  const [over, setOver] = useState<Stage | null>(null);
  const board = useQuery({ queryKey: ["board"], queryFn: api.board });
  const close = () => {
    location.hash = "#/candidaturas";
  };
  useKeys((key) => {
    if (key !== "escape" || open === null) return false;
    close();
    return true;
  });

  const move = useMutation({
    mutationFn: (m: { id: number; from: Stage; to: Stage; undoing?: boolean }) =>
      m.undoing ? api.undoMove(m.id, m.to) : api.move(m.id, m.to),
    onMutate: async ({ id, to }) => {
      await client.cancelQueries({ queryKey: ["board"] });
      client.setQueryData<BoardData>(["board"], (old) => old && moveCard(old, id, to));
    },
    onSuccess: (data, m) => {
      const label = board.data?.columns.find((c) => c.key === m.to)?.label ?? m.to;
      notify(
        `${data.company}: ${label}`,
        m.undoing ? undefined : () => move.mutate({ id: m.id, from: m.to, to: m.from, undoing: true }),
      );
    },
    onError: (e) => notify(`Não deu certo: ${e.message}`),
    onSettled: (_d, _e, { id }) => {
      client.invalidateQueries({ queryKey: ["board"] });
      client.invalidateQueries({ queryKey: ["tracking", id] });
      client.invalidateQueries({ queryKey: ["desk"] });
      client.invalidateQueries({ queryKey: ["pending"] });
    },
  });
  const drop = (to: Stage) => {
    setOver(null);
    setDragging(null);
    if (dragging && dragging.from !== to) move.mutate({ ...dragging, to });
  };

  if (board.isPending) return <p className="notice">Carregando…</p>;
  if (board.isError) return <p className="notice bad">{board.error.message}</p>;
  const { columns, steps, sources, messages_sent, messages_replied } = board.data;
  const empty = columns.every((c) => c.cards.length === 0);
  return (
    <div className={`board-page ${open !== null ? "with-panel" : ""}`}>
      <main className="board-main">
        <ol className="steps">
          {steps.map((s) => (
            <li key={s.label}>
              <strong>{s.reached}</strong> {s.label.toLowerCase()}
              {s.rate !== null && <span className="muted"> ({s.rate}%)</span>}
            </li>
          ))}
          {messages_sent > 0 && (
            <li>
              <strong>{messages_sent}</strong> e-mails enviados
              <span className="muted"> ({messages_replied} com resposta)</span>
            </li>
          )}
        </ol>
        {sources.length > 0 && (
          <details className="by-source">
            <summary>Por fonte</summary>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Fonte</th>
                    {steps.map((s) => (
                      <th key={s.label} className="num">
                        {s.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {sources.map((s) => (
                    <tr key={s.source}>
                      <td>{s.source}</td>
                      {s.reached.map((n, i) => (
                        <td key={i} className="num">
                          {n}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
        {empty && (
          <p className="notice">
            Nenhuma candidatura ainda. Na <a href="#/">Mesa</a>, envie uma vaga e aperte “Já enviei”.
          </p>
        )}
        <div className="board">
          {columns.map((c) => (
            <section
              key={c.key}
              className={over === c.key ? "column over" : "column"}
              aria-label={c.label}
              onDragOver={(e) => {
                if (!dragging) return;
                e.preventDefault();
                setOver(c.key);
              }}
              onDragLeave={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(null);
              }}
              onDrop={(e) => {
                e.preventDefault();
                drop(c.key);
              }}
            >
              <h2>
                {c.label} <span className="muted">{c.cards.length}</span>
              </h2>
              {c.cards.map((card) => (
                <a
                  key={card.job_id}
                  href={`#/candidaturas/${card.job_id}`}
                  className="card"
                  draggable
                  aria-current={card.job_id === open || undefined}
                  onDragStart={(e) => {
                    e.dataTransfer.effectAllowed = "move";
                    setDragging({ id: card.job_id, from: c.key });
                  }}
                  onDragEnd={() => {
                    setDragging(null);
                    setOver(null);
                  }}
                >
                  <CardBody card={card} stage={c.key} />
                </a>
              ))}
            </section>
          ))}
        </div>
      </main>
      {open !== null && (
        <TrackingPanel
          key={open}
          jobId={open}
          columns={columns}
          onMove={(from, to) => move.mutate({ id: open, from, to })}
          onClose={close}
          notify={notify}
        />
      )}
    </div>
  );
}

function CardBody({ card, stage }: { card: BoardCard; stage: Stage }) {
  const next = card.next_action_on ? due(card.next_action_on) : null;
  const silent = stage === "aplicadas" && !card.next_action && daysSince(card.since) >= FOLLOW_UP_DAYS;
  return (
    <>
      <span className="card-title">{card.title}</span>
      <span className="muted">
        {card.company}, {ago(card.since)}
        {card.closed && " · fora do ar"}
      </span>
      {card.next_action && (
        <span className={next?.now ? "warn" : ""}>
          {card.next_action}
          {next && ` (${next.text})`}
        </span>
      )}
      {silent && <span className="warn">Sem resposta, hora de cobrar</span>}
    </>
  );
}

export function moveCard(board: BoardData, id: number, to: Stage): BoardData {
  const card = board.columns.flatMap((c) => c.cards).find((c) => c.job_id === id);
  if (!card) return board;
  return {
    ...board,
    columns: board.columns.map((c) => {
      const others = c.cards.filter((x) => x.job_id !== id);
      return { ...c, cards: c.key === to ? [{ ...card, since: new Date().toISOString() }, ...others] : others };
    }),
  };
}
