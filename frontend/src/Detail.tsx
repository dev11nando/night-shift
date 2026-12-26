import type { Action, JobDetail } from "./api";
import { Contacts } from "./Contacts";
import { day, salary, snoozeOptions, STACKS } from "./format";
import { FormGuide } from "./FormGuide";

interface Props {
  job: JobDetail;
  pending: boolean;
  opened: boolean;
  snoozing: boolean;
  onApply: () => void;
  onDecide: (action: Action, until?: Date) => void;
  onSnooze: () => void;
  notify: (text: string) => void;
}

export function Detail(props: Props) {
  const { job, pending, opened, snoozing, onApply, onDecide, onSnooze, notify } = props;
  const facts = [
    job.stack && job.description && STACKS[job.stack],
    job.level,
    job.work_model,
    job.contract?.toUpperCase(),
    salary(job),
    job.location ?? "local não informado",
    job.source,
  ].filter(Boolean);

  const copyLetter = async () => {
    try {
      await navigator.clipboard.writeText(job.letter!);
      notify("Carta copiada");
    } catch {
      notify("Não consegui copiar. Selecione o texto da carta.");
    }
  };

  return (
    <article>
      <div className="detail-body">
        <h1>{job.title}</h1>
        <p className="company">
          {job.company_id ? <a href={`#/empresas/${job.company_id}`}>{job.company}</a> : job.company}
        </p>
        <p className="muted facts">{facts.join(" · ")}</p>
        {job.closed && (
          <p className="notice bad">
            Esta vaga saiu do ar.{pending && " Se você já tinha enviado, aperte “Já enviei” para acompanhar."}
          </p>
        )}

        {job.rationale && <p>{job.rationale}</p>}
        {job.red_flags.length > 0 && (
          <ul className="flags">
            {job.red_flags.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        )}

        <h2>Para a candidatura</h2>
        <dl className="kit">
          <dt>CV</dt>
          <dd>
            {job.cv_name ? (
              <a href={`/api/jobs/${job.id}/cv`} target="_blank" rel="noopener">
                {job.cv_name}
              </a>
            ) : (
              <span className="muted">
                Não encontrado. Gere com <code>night-shift cv pdf</code>.
              </span>
            )}
          </dd>
          <dt>Carta</dt>
          <dd>
            {job.letter ? (
              <details>
                <summary>Ver carta</summary>
                {job.letter_subject && <p className="muted">Assunto: {job.letter_subject}</p>}
                <p className="letter">{job.letter}</p>
                <button onClick={copyLetter}>Copiar carta</button>
              </details>
            ) : (
              <span className="muted">Sem carta para esta vaga.</span>
            )}
          </dd>
          {job.apply && (
            <>
              <dt>Envio</dt>
              <dd>
                {assisted(job.apply)}
                {job.apply.shots.length > 0 && (
                  <span className="links">
                    {job.apply.shots.map((kind) => (
                      <a key={kind} href={`/api/jobs/${job.id}/shot/${kind}`} target="_blank" rel="noopener">
                        {kind === "preenchido" ? "Print do formulário" : "Print da confirmação"}
                      </a>
                    ))}
                  </span>
                )}
              </dd>
            </>
          )}
        </dl>
        <Contacts company={job.company} />

        {pending && job.has_form && <FormGuide jobId={job.id} notify={notify} />}

        <h2>Descrição</h2>
        {job.description ? (
          <p className="description">{job.description}</p>
        ) : (
          <p className="muted">A descrição está só no site da empresa.</p>
        )}
      </div>

      <div className="actions">
        {pending ? (
          <>
            {snoozing && (
              <div className="snooze" role="group" aria-label="Adiar até">
                {snoozeOptions().map((o) => (
                  <button key={o.key} onClick={() => onDecide("snooze", o.until)}>
                    {o.label}, {day(o.until.toISOString())} <kbd>{o.key}</kbd>
                  </button>
                ))}
              </div>
            )}
            <button className={opened ? "" : "primary"} onClick={onApply}>
              {opened ? "Abrir de novo" : "Candidatar"} <kbd>1</kbd>
            </button>
            <button className={opened ? "primary" : ""} onClick={() => onDecide("applied")}>
              Já enviei <kbd>e</kbd>
            </button>
            {!job.closed && (
              <button onClick={onSnooze} aria-expanded={snoozing}>
                Adiar <kbd>h</kbd>
              </button>
            )}
            <button onClick={() => onDecide("discard")}>
              Descartar <kbd>2</kbd>
            </button>
          </>
        ) : (
          <>
            <button onClick={onApply}>
              Abrir vaga <kbd>1</kbd>
            </button>
            <button onClick={() => onDecide("undo")}>Voltar para a fila</button>
          </>
        )}
      </div>
    </article>
  );
}

function assisted(a: NonNullable<JobDetail["apply"]>): string {
  if (!a.sent && a.filled === 0) return "O site não deixou preencher sozinho; faça por aqui.";
  const fields = `${a.filled} ${a.filled === 1 ? "campo preenchido" : "campos preenchidos"}`;
  return [
    a.sent ? "Enviada com o night-shift" : "Formulário preenchido, sem envio",
    fields,
    a.resume_attached && "CV anexado",
    a.unanswered > 0 && `${a.unanswered} ${a.unanswered === 1 ? "obrigatória ficou" : "obrigatórias ficaram"} para você`,
    a.captcha && "tem captcha",
  ]
    .filter(Boolean)
    .join(", ");
}
