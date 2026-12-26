import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type Message, type MessageAction, type MessagesData, type MessageText, type MessageView } from "./api";
import type { Notify } from "./App";
import { day, safeUrl } from "./format";
import { useGmail } from "./Gmail";
import { useKeys } from "./keys";

const VIEWS: [MessageView, string][] = [
  ["prontas", "Prontas"],
  ["sem-email", "Sem e-mail"],
  ["enviadas", "Enviadas"],
  ["descartadas", "Descartadas"],
];
const EMPTY: Record<MessageView, string> = {
  prontas: "Nenhum e-mail pronto. Eles são escritos em “Buscar vagas”.",
  "sem-email": "Nenhum rascunho sem e-mail.",
  enviadas: "Nenhum e-mail enviado ainda.",
  descartadas: "Nenhum e-mail descartado.",
};
const DONE: Record<MessageAction, string> = {
  sent: "Marcada como enviada",
  discard: "Descartada",
  replied: "Responderam",
  undo: "Desfeito",
};

const REPLY = { reply: "Resposta", auto: "Resposta automática", bounce: "O e-mail não chegou" };

/** Abre o Gmail com o e-mail escrito. O CV você anexa lá. */
export function gmailUrl(m: MessageText): string {
  const query = new URLSearchParams({ view: "cm", fs: "1", to: m.to, su: m.subject, body: m.body });
  return `https://mail.google.com/mail/?${query}`;
}

let warnedAt = 0;

interface Props {
  notify: Notify;
  startView?: string;
  startId: number | null;
}

export function Messages({ notify, startView, startId }: Props) {
  const client = useQueryClient();
  const [view, setView] = useState<MessageView>(VIEWS.find(([v]) => v === startView)?.[0] ?? "prontas");
  const [selected, setSelected] = useState<number | null>(startId);
  // O que você está escrevendo, por mensagem: trocar de mensagem não perde o texto.
  const [drafts, setDrafts] = useState<Record<number, MessageText>>({});
  const [opened, setOpened] = useState<number | null>(null);
  const list = useQuery({
    queryKey: ["messages", view],
    queryFn: () => api.messages(view),
    placeholderData: keepPreviousData,
  });
  const items = list.data?.items ?? [];
  const current = items.find((m) => m.id === selected) ?? items[0];
  const saved: MessageText | null = current
    ? { to: current.to ?? "", subject: current.subject, body: current.body }
    : null;
  const text = current ? (drafts[current.id] ?? saved!) : null;
  const dirty = !!text && !!saved && (["to", "subject", "body"] as const).some((k) => text[k].trim() !== saved[k].trim());

  const gmail = useGmail().data;
  const connected = gmail?.connected ?? false;
  // O e-mail que está esperando você confirmar o envio.
  const [confirming, setConfirming] = useState<number | null>(null);
  const cv = list.data?.cv_name;

  const refresh = () => {
    client.invalidateQueries({ queryKey: ["messages"] });
    client.invalidateQueries({ queryKey: ["company"] });
    client.invalidateQueries({ queryKey: ["pending"] });
  };
  const edit = useMutation({
    mutationFn: (m: { id: number; text: MessageText }) => api.editMessage(m.id, m.text),
    onSuccess: (row, m) => {
      client.setQueryData<MessagesData>(
        ["messages", view],
        (old) => old && { ...old, items: old.items.map((x) => (x.id === m.id ? row : x)) },
      );
      setDrafts(({ [m.id]: _, ...rest }) => rest);
      // Sem e-mail → com e-mail muda de lista; ao recarregar, ela sai desta.
      notify(view === "sem-email" && row.to ? "Salva em Prontas" : "Mensagem salva");
    },
    onError: (e) => notify(`Não salvei: ${e.message}`),
    onSettled: refresh,
  });
  const decision = useMutation({
    mutationFn: async (d: { message: Message; action: MessageAction; text?: MessageText }) => {
      // O que fica registrado como enviado é o texto que estava na tela.
      if (d.text) await api.editMessage(d.message.id, d.text);
      return api.decideMessage(d.message.id, d.action);
    },
    onSuccess: (_, { message, action }) => {
      const i = items.findIndex((m) => m.id === message.id);
      if (action !== "replied" && i >= 0) setSelected((items[i + 1] ?? items[i - 1])?.id ?? null);
      setDrafts(({ [message.id]: _gone, ...rest }) => rest);
      notify(
        `${DONE[action]}: ${message.company}`,
        action === "undo" ? undefined : () => decision.mutate({ message, action: "undo" }),
      );
    },
    onError: (e) => notify(`Não deu certo: ${e.message}`),
    onSettled: refresh,
  });

  const viaGmail = useMutation({
    mutationFn: async (d: { message: Message; text: MessageText; send: boolean }) => {
      // O salvo tem que ser o que você está vendo; o servidor confere de novo antes de enviar.
      const m = d.send || dirty ? await api.editMessage(d.message.id, d.text) : d.message;
      return d.send
        ? api.sendMessage(m.id, { to: m.to ?? "", subject: m.subject, body: m.body })
        : api.draftMessage(m.id);
    },
    onSuccess: (row, { message, send }) => {
      const i = items.findIndex((m) => m.id === message.id);
      if (row.status !== "draft" && i >= 0) setSelected((items[i + 1] ?? items[i - 1])?.id ?? null);
      setDrafts(({ [message.id]: _gone, ...rest }) => rest);
      notify(send ? `Enviada: ${message.company}` : "Rascunho com o CV criado no seu Gmail");
    },
    onError: (e, { send }) => notify(`${send ? "Não enviei" : "Não criei o rascunho"}: ${e.message}`),
    onSettled: () => {
      setConfirming(null);
      refresh();
    },
  });
  // Procura respostas quando você abre a tela e a cada 5 minutos com ela aberta.
  const check = useQuery({
    queryKey: ["gmail-check"],
    queryFn: () => api.checkGmail(),
    enabled: connected,
    refetchInterval: 300_000,
    retry: false,
  });
  const found = check.data;
  const foundAt = check.dataUpdatedAt;
  useEffect(() => {
    // Voltar para a tela traz o resultado guardado: cada resultado avisa uma vez só.
    if (!found || foundAt === warnedAt) return;
    warnedAt = foundAt;
    if (found.replies + found.sent + found.bounced === 0) return;
    client.invalidateQueries({ queryKey: ["messages"] });
    client.invalidateQueries({ queryKey: ["pending"] });
    if (found.replies) notify(found.replies === 1 ? "Chegou uma resposta" : `Chegaram ${found.replies} respostas`);
    else if (found.bounced) notify("Um e-mail não chegou. Veja em Enviadas");
  }, [found, foundAt, client, notify]);

  const isDraft = current?.status === "draft";
  const decide = (action: MessageAction) => {
    if (current && !decision.isPending && !viaGmail.isPending)
      decision.mutate({ message: current, action, text: action === "sent" && dirty ? text! : undefined });
  };
  const openGmail = () => {
    if (!current || !text?.to.trim()) return;
    window.open(gmailUrl(text), "_blank", "noopener");
    setOpened(current.id);
    if (dirty) edit.mutate({ id: current.id, text });
  };
  const askToSend = () => {
    if (current && text?.to.trim() && cv && !viaGmail.isPending) setConfirming(current.id);
  };
  const move = (step: number) => {
    const next = items[items.findIndex((m) => m.id === current?.id) + step];
    if (next) setSelected(next.id);
  };
  useKeys((key, repeat) => {
    if (key === "j" || key === "arrowdown") move(1);
    else if (key === "k" || key === "arrowup") move(-1);
    else if (repeat || !isDraft) return false;
    else if (key === "1" && connected) askToSend();
    else if (key === "1") openGmail();
    else if (key === "e") decide("sent");
    else if (key === "2") decide("discard");
    else return false;
    return true;
  });

  const change = (part: Partial<MessageText>) =>
    current && setDrafts((d) => ({ ...d, [current.id]: { ...(d[current.id] ?? saved!), ...part } }));
  return (
    <div className="cols">
      <aside className="list-pane">
        <div className="filters">
          <select
            aria-label="Lista"
            value={view}
            onChange={(e) => {
              setView(e.target.value as MessageView);
              setSelected(null);
            }}
          >
            {VIEWS.map(([key, label]) => (
              <option key={key} value={key}>
                {label}
                {list.data ? ` (${list.data.counts[key]})` : ""}
              </option>
            ))}
          </select>
        </div>
        {list.isError && <p className="notice bad">{list.error.message}</p>}
        {list.isPending && <p className="notice">Carregando…</p>}
        {list.data && items.length === 0 && <p className="notice">{EMPTY[view]}</p>}
        <ul className="rows">
          {items.map((m) => (
            <li key={m.id}>
              <button className="row" aria-current={m.id === current?.id || undefined} onClick={() => setSelected(m.id)}>
                <span className="row-text">
                  <span className="row-title">{m.company}</span>
                  <span className="muted">
                    {m.status === "replied" && "Responderam, "}
                    {m.reply?.kind === "bounce" && "Não chegou, "}
                    {m.sent_at ? `enviada ${day(m.sent_at)}` : (m.to ?? "sem e-mail")}
                    {drafts[m.id] && " · não salva"}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <main className="detail-pane">
        {current && text && (
          <article>
            <div className="detail-body">
              <h1>
                <a href={`#/empresas/${current.company_id}`}>{current.company}</a>
              </h1>
              {current.about && <p className="muted">{current.about}</p>}
              <p className="links">
                <a href={current.linkedin_url} target="_blank" rel="noopener">
                  Recrutadores no LinkedIn
                </a>
                {current.contact_source && safeUrl(current.contact_source) && (
                  <a href={safeUrl(current.contact_source)!} target="_blank" rel="noopener">
                    Onde o e-mail está publicado
                  </a>
                )}
                {cv && (
                  <a href={`/api/profile/cv/${cv}`} download>
                    {connected ? "Ver o CV que vai anexado" : "Baixar o CV para anexar"}
                  </a>
                )}
                {gmail && !connected && <a href="#/perfil">Ligar o Gmail para enviar daqui</a>}
              </p>
              {current.reply && (
                <section className="reply">
                  <h2>{REPLY[current.reply.kind]}</h2>
                  <p className="muted">
                    {current.reply.sender}, {day(current.reply.at)}
                  </p>
                  <p>{current.reply.text}</p>
                </section>
              )}
              {current.gmail_thread && !isDraft && (
                <p>
                  <a href={`https://mail.google.com/mail/#all/${current.gmail_thread}`} target="_blank" rel="noopener">
                    Abrir a conversa no Gmail
                  </a>
                </p>
              )}
              {check.isError && <p className="notice bad">Não consegui ver as respostas: {check.error.message}</p>}
              <label className="field">
                Para
                <input
                  type="email"
                  value={text.to}
                  readOnly={!isDraft}
                  maxLength={320}
                  placeholder="Sem e-mail público. Preencha se achar um"
                  onChange={(e) => change({ to: e.target.value })}
                />
              </label>
              <label className="field">
                Assunto
                <input value={text.subject} readOnly={!isDraft} maxLength={300} onChange={(e) => change({ subject: e.target.value })} />
              </label>
              <label className="field">
                Mensagem
                <textarea
                  className="message"
                  value={text.body}
                  readOnly={!isDraft}
                  maxLength={5000}
                  onChange={(e) => change({ body: e.target.value })}
                />
              </label>
              {dirty && (
                <div className="buttons">
                  <button disabled={edit.isPending} onClick={() => edit.mutate({ id: current.id, text })}>
                    Salvar texto
                  </button>
                  <button onClick={() => setDrafts(({ [current.id]: _, ...rest }) => rest)}>Voltar ao original</button>
                </div>
              )}
            </div>
            <div className="actions">
              {isDraft && confirming === current.id ? (
                <div className="confirm" role="group" aria-label="Confirmar envio">
                  <p>
                    Enviar para <strong>{text.to}</strong>
                    {gmail?.email && ` pela conta ${gmail.email}`}, com {cv} anexado? Não dá para desfazer.
                  </p>
                  <button
                    className="primary"
                    disabled={viaGmail.isPending}
                    onClick={() => viaGmail.mutate({ message: current, text, send: true })}
                  >
                    {viaGmail.isPending ? "Enviando…" : "Enviar agora"}
                  </button>
                  <button disabled={viaGmail.isPending} onClick={() => setConfirming(null)}>
                    Cancelar
                  </button>
                </div>
              ) : isDraft && connected ? (
                <>
                  <button className="primary" disabled={!text.to.trim() || !cv || viaGmail.isPending} onClick={askToSend}>
                    Enviar <kbd>1</kbd>
                  </button>
                  <button
                    disabled={!text.to.trim() || !cv || viaGmail.isPending}
                    onClick={() => viaGmail.mutate({ message: current, text, send: false })}
                  >
                    {current.gmail_draft ? "Atualizar rascunho no Gmail" : "Criar rascunho no Gmail"}
                  </button>
                  <button onClick={() => decide("sent")}>
                    Já enviei <kbd>e</kbd>
                  </button>
                  <button onClick={() => decide("discard")}>
                    Descartar <kbd>2</kbd>
                  </button>
                </>
              ) : isDraft ? (
                <>
                  <button className={opened === current.id ? "" : "primary"} disabled={!text.to.trim()} onClick={openGmail}>
                    Abrir no Gmail <kbd>1</kbd>
                  </button>
                  <button className={opened === current.id ? "primary" : ""} onClick={() => decide("sent")}>
                    Já enviei <kbd>e</kbd>
                  </button>
                  <button onClick={() => decide("discard")}>
                    Descartar <kbd>2</kbd>
                  </button>
                </>
              ) : (
                <>
                  {current.status === "sent" && (
                    <button className="primary" onClick={() => decide("replied")}>
                      Responderam
                    </button>
                  )}
                  {(current.status !== "sent" || !current.gmail_thread || current.gmail_draft) && (
                    <button onClick={() => decide("undo")}>
                      {current.status === "replied" ? "Não responderam" : "Voltar para enviar"}
                    </button>
                  )}
                </>
              )}
            </div>
          </article>
        )}
      </main>
    </div>
  );
}
