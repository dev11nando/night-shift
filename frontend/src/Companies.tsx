import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api, type CompanyRow, type MessageView } from "./api";
import { Contacts } from "./Contacts";
import { scoreClass } from "./Desk";
import { day, safeUrl, STATUS } from "./format";
import { useKeys } from "./keys";

const SECTORS: Record<string, string> = {
  fintech: "Fintech",
  banco_digital: "Banco digital",
  ia: "IA",
  fundo: "Fundo",
  tech: "Tecnologia",
};

function summary(c: CompanyRow): string {
  const parts = [];
  if (c.applications) parts.push(`${c.applications} candidatura${c.applications > 1 ? "s" : ""}`);
  if (c.open_jobs) parts.push(`${c.open_jobs} vaga${c.open_jobs > 1 ? "s" : ""}`);
  if (c.messages) parts.push(`${c.messages} mensage${c.messages > 1 ? "ns" : "m"}`);
  return parts.join(", ") || "sem vaga para você agora";
}

export function Companies({ selected }: { selected: number | null }) {
  const [q, setQ] = useState("");
  const search = useRef<HTMLInputElement>(null);
  const list = useQuery({
    queryKey: ["companies", q],
    queryFn: () => api.companies(q),
    placeholderData: keepPreviousData,
  });
  useKeys((key) => {
    if (key !== "/") return false;
    search.current?.focus();
    return true;
  });
  const rows = list.data ?? [];
  const current = selected ?? rows[0]?.id ?? null;
  return (
    <div className="cols">
      <aside className="list-pane">
        <div className="filters">
          <input
            ref={search}
            type="search"
            aria-label="Buscar empresa"
            placeholder="Buscar empresa  /"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        {list.isError && <p className="notice bad">{list.error.message}</p>}
        {list.isPending && <p className="notice">Carregando…</p>}
        {list.data && rows.length === 0 && <p className="notice">Nenhuma empresa com esse nome.</p>}
        <ul className="rows">
          {rows.map((c) => (
            <li key={c.id}>
              <a className="row" href={`#/empresas/${c.id}`} aria-current={c.id === current || undefined}>
                <span className="row-text">
                  <span className="row-title">{c.name}</span>
                  <span className="muted">{summary(c)}</span>
                </span>
              </a>
            </li>
          ))}
        </ul>
      </aside>
      <main className="detail-pane">{current !== null && <Company key={current} id={current} />}</main>
    </div>
  );
}

function messageView(m: { status: string; to: string | null }): MessageView {
  if (m.status === "draft") return m.to ? "prontas" : "sem-email";
  return m.status === "discarded" ? "descartadas" : "enviadas";
}

function Out({ url, label }: { url: string | null; label: string }) {
  const safe = url && safeUrl(url);
  return safe ? (
    <a href={safe} target="_blank" rel="noopener">
      {label}
    </a>
  ) : null;
}

function Company({ id }: { id: number }) {
  const query = useQuery({ queryKey: ["company", id], queryFn: () => api.company(id) });
  if (query.isPending) return <p className="notice">Carregando…</p>;
  if (query.isError) return <p className="notice bad">{query.error.message}</p>;
  const c = query.data;
  return (
    <article>
      <div className="detail-body">
        <h1>{c.name}</h1>
        {c.sector && <p className="muted facts">{SECTORS[c.sector] ?? c.sector}</p>}
        {c.about && <p>{c.about}</p>}
        <p className="links">
          <Out url={c.website} label="Site" />
          <Out url={c.careers_url} label="Carreiras" />
          <Out url={c.linkedin_url} label="Recrutadores no LinkedIn" />
        </p>
        <p>
          {c.contact ? (
            <>
              Contato público: {c.contact} <Out url={c.contact_source} label="(onde achei)" />
            </>
          ) : (
            <span className="muted">Sem e-mail público no site.</span>
          )}
        </p>

        <h2>Vagas</h2>
        {c.jobs.length === 0 && <p className="muted">Nenhuma vaga para o seu perfil até agora.</p>}
        <ul className="plain">
          {c.jobs.map((j) => {
            const inFunnel = !["queued", "discarded"].includes(j.status);
            return (
              <li key={j.id}>
                <span className={`score ${scoreClass(j.score)}`}>{j.score ?? "–"}</span>
                <a href={inFunnel ? `#/candidaturas/${j.id}` : `#/vaga/${j.id}`}>{j.title}</a>
                <span className="muted">
                  {[j.status !== "queued" && STATUS[j.status], j.closed && "fechada"].filter(Boolean).join(", ")}
                </span>
              </li>
            );
          })}
        </ul>

        <Contacts company={c.name} explain />

        <h2>Mensagens</h2>
        {c.messages.length === 0 && <p className="muted">Nenhuma mensagem escrita para esta empresa.</p>}
        <ul className="plain">
          {c.messages.map((m) => (
            <li key={m.id}>
              <a href={`#/mensagens/${messageView(m)}/${m.id}`}>{m.subject}</a>
              <span className="muted">
                {STATUS[m.status]}, {day(m.sent_at ?? m.created_at)}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </article>
  );
}
