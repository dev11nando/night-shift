import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Answers, type Preferences, type Profile as ProfileData } from "./api";
import type { Notify } from "./App";
import { ContactsImport } from "./Contacts";
import { GmailSetup } from "./Gmail";
import { STACKS } from "./format";

export function Profile({ notify }: { notify: Notify }) {
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile });
  const answers = useQuery({ queryKey: ["answers"], queryFn: api.answers });
  return (
    <main className="page">
      <h1>Meu perfil</h1>

      <h2>Respostas dos formulários</h2>
      <p className="muted">
        Responda uma vez; a Mesa e a extensão usam daqui. CPF, gênero, raça, deficiência e aceite de termos nunca entram.
      </p>
      {answers.isPending && <p className="notice">Carregando…</p>}
      {answers.isError && <p className="notice bad">{answers.error.message}</p>}
      {answers.data && <AnswerList data={answers.data} notify={notify} />}

      <h2>O que você procura</h2>
      {profile.isPending && <p className="notice">Carregando…</p>}
      {profile.isError && <p className="notice bad">{profile.error.message}</p>}
      {profile.data && (
        <>
          <PreferencesForm key={JSON.stringify(profile.data.preferences)} saved={profile.data.preferences} notify={notify} />
          <Cvs cvs={profile.data.cvs} />
        </>
      )}

      <GmailSetup notify={notify} />
      <ContactsImport notify={notify} />
    </main>
  );
}

function AnswerList({ data, notify }: { data: Answers; notify: Notify }) {
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: (a: { key: string; value: string; label: string }) => api.answer(a, a.value),
    onSuccess: (r) => notify(r.message),
    onError: (e) => notify(e.message),
    onSettled: () => {
      client.invalidateQueries({ queryKey: ["answers"] });
      client.invalidateQueries({ queryKey: ["form"] });
    },
  });
  const blank = data.topics.filter((t) => !t.value && !t.known);
  const filled = data.topics.filter((t) => t.value || t.known);
  const topic = (t: Answers["topics"][number]) => (
    <li key={t.key}>
      <label className="answer">
        <span>
          {t.label}
          {t.help && <small className="muted">{t.help}</small>}
        </span>
        {t.options ? (
          <select value={t.value} onChange={(e) => save.mutate({ key: t.key, label: "", value: e.target.value })}>
            <option value="">{t.known ? `${t.known} (do seu CV)` : "Sem resposta"}</option>
            {t.options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        ) : (
          <SavingInput value={t.value} placeholder={t.known} save={(value) => save.mutate({ key: t.key, label: "", value })} />
        )}
      </label>
    </li>
  );
  return (
    <>
      {blank.length > 0 && (
        <>
          <h3>Falta responder ({blank.length})</h3>
          <ul className="plain answers">{blank.map(topic)}</ul>
        </>
      )}
      <details open={blank.length === 0}>
        <summary>Já respondidas ({filled.length + data.specific.length})</summary>
        <ul className="plain answers">
          {filled.map(topic)}
          {data.specific.map((a) => (
            <li key={a.key}>
              <label className="answer">
                <span>{a.label}</span>
                <SavingInput value={a.value} save={(value) => save.mutate({ key: a.key, label: a.label, value })} />
              </label>
            </li>
          ))}
        </ul>
      </details>
    </>
  );
}

/** Salva ao sair do campo ou no Enter, só se mudou. */
function SavingInput({ value, placeholder, save }: { value: string; placeholder?: string; save: (v: string) => void }) {
  return (
    <input
      key={value}
      defaultValue={value}
      placeholder={placeholder}
      maxLength={2000}
      autoComplete="off"
      onBlur={(e) => e.target.value.trim() !== value && save(e.target.value.trim())}
      onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
    />
  );
}

const LEVELS: [string, string][] = [["junior", "Júnior"], ["pleno", "Pleno"], ["senior", "Sênior"]];
const MODELS: [string, string][] = [["remoto", "Remoto"], ["hibrido", "Híbrido"], ["presencial", "Presencial"]];
const CONTRACTS: [string, string][] = [["clt", "CLT"], ["pj", "PJ"]];
type TermKey = "locations" | "title_keywords" | "keywords" | "blocked_keywords" | "gupy_search_terms";
const TERMS: [TermKey, string, string][] = [
  ["locations", "Cidades", "Para presencial e híbrido"],
  ["title_keywords", "O título precisa ter uma destas", ""],
  ["keywords", "O anúncio precisa citar uma destas", "Vazio aceita qualquer uma"],
  ["blocked_keywords", "Corta se o título tiver", ""],
  ["gupy_search_terms", "Buscas na Gupy", ""],
];

const split = (text: string) => text.split(/[,\n]/).map((t) => t.trim()).filter(Boolean);

function Checks(props: { label: string; options: [string, string][]; value: string[]; onChange: (v: string[]) => void }) {
  const { label, options, value, onChange } = props;
  return (
    <fieldset>
      <legend>{label}</legend>
      {options.map(([key, text]) => (
        <label key={key}>
          <input
            type="checkbox"
            checked={value.includes(key)}
            // Mantém a ordem do arquivo: nela, o primeiro nível é o preferido.
            onChange={(e) => onChange(e.target.checked ? [...value, key] : value.filter((v) => v !== key))}
          />
          {text}
        </label>
      ))}
    </fieldset>
  );
}

function PreferencesForm({ saved, notify }: { saved: Preferences; notify: Notify }) {
  const client = useQueryClient();
  const [p, setP] = useState(saved);
  // O texto fica como você digita; vira lista só ao salvar.
  const [terms, setTerms] = useState(
    () => Object.fromEntries(TERMS.map(([k]) => [k, saved[k].join(", ")])) as Record<TermKey, string>,
  );
  const [salary, setSalary] = useState(() =>
    Object.fromEntries(
      LEVELS.map(([k]) => [k, { clt: String(saved.salary[k]?.clt_min ?? ""), pj: String(saved.salary[k]?.pj_min ?? "") }]),
    ),
  );
  const next: Preferences = {
    ...p,
    ...(Object.fromEntries(TERMS.map(([k]) => [k, split(terms[k])])) as Record<TermKey, string[]>),
    salary: Object.fromEntries(
      LEVELS.filter(([k]) => salary[k]!.clt).map(([k]) => [
        k,
        { clt_min: Number(salary[k]!.clt), pj_min: salary[k]!.pj ? Number(salary[k]!.pj) : null },
      ]),
    ),
  };
  const changed = canonical(next) !== canonical(saved);
  const save = useMutation({
    mutationFn: () => api.savePreferences(next),
    onSuccess: (r) => {
      const effects = [r.back && `${r.back} vaga(s) voltaram`, r.cut && `${r.cut} saíram`].filter(Boolean).join(", ");
      notify(effects ? `Preferências salvas: ${effects}` : "Preferências salvas");
      client.setQueryData<ProfileData>(["profile"], (old) => old && { ...old, preferences: r.preferences });
      for (const key of ["desk", "run", "companies", "company"]) client.invalidateQueries({ queryKey: [key] });
    },
    onError: (e) => notify(`Não salvei: ${e.message}`),
  });
  const problem =
    (!p.levels.length && "Marque ao menos um nível.") ||
    (!p.work_models.length && "Marque ao menos um modelo de trabalho.") ||
    (!p.contracts.length && "Marque ao menos um contrato.") ||
    (!next.title_keywords.length && "Diga ao menos uma palavra para o título.") ||
    (LEVELS.some(([k]) => salary[k]!.pj && !salary[k]!.clt) && "Preencha o valor CLT junto com o PJ.");

  return (
    <form
      className="preferences"
      onSubmit={(e) => {
        e.preventDefault();
        if (!problem) save.mutate();
      }}
    >
      <Checks label="Níveis" options={LEVELS} value={p.levels} onChange={(levels) => setP({ ...p, levels })} />
      <Checks label="Modelo" options={MODELS} value={p.work_models} onChange={(work_models) => setP({ ...p, work_models })} />
      <Checks label="Contrato" options={CONTRACTS} value={p.contracts} onChange={(contracts) => setP({ ...p, contracts })} />

      <h3>Níveis aceitos por tipo de vaga</h3>
      {Object.entries(STACKS).map(([key, label]) => (
        <Checks
          key={key}
          label={label}
          options={LEVELS}
          value={p.stack_levels[key] ?? p.levels}
          onChange={(v) => setP({ ...p, stack_levels: { ...p.stack_levels, [key]: v } })}
        />
      ))}

      <h3>Pretensão mensal, bruto em R$</h3>
      <p className="muted">Contrato e pretensão pesam na nota, mas não cortam a vaga. PJ vazio usa CLT mais 45%.</p>
      {LEVELS.map(([key, label]) => (
        <div className="salary" key={key}>
          <span>{label}</span>
          {(["clt", "pj"] as const).map((kind) => (
            <label key={kind}>
              {kind.toUpperCase()}
              <input
                type="number"
                min={1}
                step={1}
                aria-label={`${label} ${kind.toUpperCase()}`}
                value={salary[key]![kind]}
                onChange={(e) => setSalary({ ...salary, [key]: { ...salary[key]!, [kind]: e.target.value } })}
              />
            </label>
          ))}
        </div>
      ))}

      <h3>Palavras do filtro</h3>
      <p className="muted">Separe por vírgula.</p>
      {TERMS.map(([key, label, help]) => (
        <label className="field" key={key}>
          <span>
            {label} {help && <small className="muted">({help.toLowerCase()})</small>}
          </span>
          <textarea rows={2} value={terms[key]} onChange={(e) => setTerms({ ...terms, [key]: e.target.value })} />
        </label>
      ))}

      <div className="buttons save-bar">
        <button className="primary" disabled={!changed || !!problem || save.isPending}>
          Salvar preferências
        </button>
        {changed && problem && <span className="warn">{problem}</span>}
        {changed && !problem && <span className="muted">Ao salvar, o filtro roda de novo nas vagas abertas.</span>}
      </div>
    </form>
  );
}

/** Compara sem ligar para a ordem das chaves nem para salário PJ vazio. */
function canonical(p: Preferences): string {
  const sorted = (o: Record<string, unknown>) => Object.entries(o).sort(([a], [b]) => a.localeCompare(b));
  const salary = sorted(p.salary).map(([k, v]) => [k, (v as any).clt_min, (v as any).pj_min ?? null]);
  return JSON.stringify(sorted({ ...p, salary, stack_levels: sorted(p.stack_levels) }));
}

function Cvs({ cvs }: { cvs: ProfileData["cvs"] }) {
  return (
    <>
      <h2>CVs</h2>
      {cvs.length === 0 && <p className="muted">Nenhum CV ainda. Preencha o config/cv_master.yaml.</p>}
      <ul className="plain">
        {cvs.map((c) => (
          <li key={`${c.stack}-${c.lang}`}>
            <span className="cv-name">
              {STACKS[c.stack] ?? c.stack}, {c.lang === "en" ? "inglês" : "português"}
            </span>
            {c.editable && <a href={`#/perfil/cv/${c.stack}-${c.lang}`}>Editar</a>}
            {c.name ? (
              <a href={`/api/profile/cv/${c.name}`} target="_blank" rel="noopener">
                Abrir PDF
              </a>
            ) : (
              <span className="muted">PDF ainda não gerado</span>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
