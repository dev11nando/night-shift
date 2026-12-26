import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import type { Notify } from "./App";
import { Contacts } from "./Contacts";
import { day, safeUrl } from "./format";

export function Interview({ jobId, notify }: { jobId: number; notify: Notify }) {
  const client = useQueryClient();
  const key = ["interview", jobId];
  const query = useQuery({
    queryKey: key,
    queryFn: () => api.interview(jobId),
    // Se você saiu e voltou enquanto a IA escrevia, o material aparece sozinho.
    refetchInterval: (q) => (q.state.data?.working ? 3000 : false),
  });
  const write = useMutation({
    mutationFn: () => api.writeInterview(jobId),
    onSuccess: (data) => client.setQueryData(key, data),
    onError: (e) => notify(`Não preparei: ${e.message}`),
  });
  if (query.isPending) return <p className="notice">Carregando…</p>;
  if (query.isError) return <p className="notice bad">{query.error.message}</p>;
  const { title, company, url, prep, created_at, can_write, working } = query.data;
  const busy = working || write.isPending;
  const safe = safeUrl(url);
  const gaps = prep?.topics.filter((t) => t.evidence.length === 0) ?? [];
  const strong = prep?.topics.filter((t) => t.evidence.length > 0) ?? [];
  return (
    <main className="page">
      <h1>Entrevista: {title}</h1>
      <p className="company">{company}</p>
      <p className="links">
        <a href={`#/candidaturas/${jobId}`}>Candidatura</a>
        {safe && (
          <a href={safe} target="_blank" rel="noopener">
            Abrir vaga
          </a>
        )}
      </p>
      {!prep && (
        <p className="muted">
          A IA lê a vaga e o seu CV e monta os temas para revisar, perguntas prováveis e o que perguntar à empresa. Usa o
          limite do seu plano Claude.
        </p>
      )}
      {busy && <p aria-live="polite">Escrevendo o material. Pode sair desta tela, ele fica salvo.</p>}
      {can_write && !busy && (
        <button className={prep ? "" : "primary"} onClick={() => write.mutate()}>
          {prep ? "Preparar de novo" : "Preparar entrevista"}
        </button>
      )}
      {!can_write && !prep && <p className="notice">Esta vaga não tem descrição para a IA ler.</p>}

      {prep && (
        <>
          <h2>O que a vaga procura</h2>
          <p>{prep.focus}</p>

          {strong.length > 0 && <h2>O que você tem para mostrar</h2>}
          {strong.map((t) => (
            <section key={t.name}>
              <h3>{t.name}</h3>
              <Evidence items={t.evidence} />
              <p className="muted">{t.review}</p>
            </section>
          ))}

          {gaps.length > 0 && (
            <>
              <h2>Para estudar antes</h2>
              <p className="muted">A vaga cobra e a IA não achou no seu CV.</p>
              <ul className="gaps">
                {gaps.map((t) => (
                  <li key={t.name}>
                    <strong>{t.name}</strong> {t.review}
                  </li>
                ))}
              </ul>
            </>
          )}

          <h2>Perguntas prováveis</h2>
          <p className="muted">Responda em voz alta antes de abrir a dica.</p>
          {prep.questions.map((q) => (
            <details key={q.question} className="question-card">
              <summary>{q.question}</summary>
              {q.tip && <p>{q.tip}</p>}
              <Evidence items={q.evidence} />
            </details>
          ))}

          {prep.ask.length > 0 && (
            <>
              <h2>Para você perguntar</h2>
              <ul className="gaps">
                {prep.ask.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </>
          )}
          {created_at && (
            <p className="muted">Escrito pela IA em {day(created_at)}. As frases em destaque são do seu CV.</p>
          )}
        </>
      )}
      <Contacts company={company} />
    </main>
  );
}

function Evidence({ items }: { items: string[] }) {
  return (
    <>
      {items.map((text) => (
        <blockquote key={text}>{text}</blockquote>
      ))}
    </>
  );
}
