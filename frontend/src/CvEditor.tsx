import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { api, type Bullet, type Cv, type CvDoc, type CvPreview } from "./api";
import type { Notify } from "./App";
import { STACKS } from "./format";

/** Cursos e habilidades ficam como texto enquanto você digita; viram lista ao salvar. */
interface Draft {
  cv: Cv;
  courses: string;
  skills: string;
  version: string;
}

// O que você não salvou sobrevive a trocar de tela (não a fechar a aba: aí o navegador avisa).
const drafts = new Map<string, Draft>();
let created = 0;

const lines = (text: string) => text.split("\n").map((t) => t.trim()).filter(Boolean);
const terms = (text: string) => text.split(/[,\n]/).map((t) => t.trim()).filter(Boolean);
const open = (d: CvDoc): Draft => ({
  cv: d.cv,
  courses: d.cv.courses.join("\n"),
  skills: d.cv.skills.join(", "),
  version: d.version,
});
const close = (d: Draft): Cv => ({ ...d.cv, courses: lines(d.courses), skills: terms(d.skills) });
const newBullet = (): Bullet => ({ id: `new:${++created}`, text: "", tags: [] });

const LANGS: Record<string, string> = { pt: "português", en: "inglês" };

export function CvEditor({ name, notify }: { name: string; notify: Notify }) {
  const [stack = "", lang = ""] = name.split("-");
  const doc = useQuery({
    queryKey: ["cv", name],
    queryFn: () => api.cv(stack, lang),
    refetchOnWindowFocus: false,
  });
  const other = lang === "pt" ? "en" : "pt";
  return (
    <main className="cv-page">
      <div className="cv-form">
        <p className="links">
          <a href="#/perfil">Voltar ao Meu perfil</a>
          {doc.data?.has_other && <a href={`#/perfil/cv/${stack}-${other}`}>Abrir a versão em {LANGS[other]}</a>}
        </p>
        <h1>
          CV {STACKS[stack] ?? stack}, {LANGS[lang] ?? lang}
        </h1>
        {doc.isPending && <p className="notice">Carregando…</p>}
        {doc.isError && <p className="notice bad">{doc.error.message}</p>}
        {doc.data && <Form key={doc.data.version} name={name} stack={stack} lang={lang} doc={doc.data} notify={notify} />}
      </div>
    </main>
  );
}

function Form(props: { name: string; stack: string; lang: string; doc: CvDoc; notify: Notify }) {
  const { name, stack, lang, doc, notify } = props;
  const client = useQueryClient();
  const [draft, setDraft] = useState(() => drafts.get(name) ?? open(doc));
  const cv = close(draft);
  const body = JSON.stringify(cv);
  const changed = body !== JSON.stringify(close(open(doc)));

  useEffect(() => {
    if (!changed) {
      drafts.delete(name);
      return;
    }
    drafts.set(name, draft);
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [name, draft, changed]);

  const store = (saved: CvDoc) => {
    drafts.delete(name);
    client.setQueryData(["cv", name], saved);
    // A outra versão mostra o que ficou diferente desta.
    client.invalidateQueries({ queryKey: ["cv", `${stack}-${lang === "pt" ? "en" : "pt"}`] });
    client.invalidateQueries({ queryKey: ["profile"] });
  };
  const save = useMutation({
    mutationFn: () => api.saveCv(stack, lang, cv, draft.version),
    onSuccess: (saved) => {
      store(saved);
      setDraft(open(saved));
      notify("CV salvo e PDF atualizado", () => {
        api.saveCv(stack, lang, doc.cv, saved.version).then(
          (back) => {
            store(back);
            notify("CV de volta à versão anterior");
          },
          (e: Error) => notify(`Não desfiz: ${e.message}`),
        );
      });
    },
    onError: (e) => notify(`Não salvei: ${e.message}`),
  });
  const discard = async () => {
    drafts.delete(name);
    const fresh = await client.fetchQuery({ queryKey: ["cv", name], queryFn: () => api.cv(stack, lang) }).catch(() => doc);
    setDraft(open(fresh));
  };

  const set = (patch: Partial<Cv>) => setDraft((d) => ({ ...d, cv: { ...d.cv, ...patch } }));
  const c = draft.cv;
  /** Troca, tira ou põe um item numa lista do CV. */
  const list = <K extends "experiences" | "projects" | "education" | "languages">(key: K) => ({
    change: (i: number, patch: Partial<Cv[K][number]>) =>
      set({ [key]: c[key].map((x, n) => (n === i ? { ...x, ...patch } : x)) } as Partial<Cv>),
    remove: (i: number) => set({ [key]: (c[key] as unknown[]).filter((_, n) => n !== i) } as Partial<Cv>),
  });
  const exp = list("experiences");
  const proj = list("projects");
  const edu = list("education");
  const langs = list("languages");

  return (
    <>
      <p className="muted">
        Este CV vai para toda vaga {STACKS[stack] ?? stack} em {LANGS[lang]}. Escreva só o que é verdade: a nota, a carta e
        os e-mails também saem daqui.
      </p>
      {doc.gaps.length > 0 && (
        <div className="flags">
          <strong>As duas versões estão diferentes</strong>
          <ul>
            {doc.gaps.map((g) => (
              <li key={g}>{g}</li>
            ))}
          </ul>
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
        // Enter num campo curto não pode gravar o CV sem querer.
        onKeyDown={(e) => e.key === "Enter" && e.target instanceof HTMLInputElement && e.preventDefault()}
      >
        <h2>Topo</h2>
        <p className="muted">
          {doc.name}, {doc.email}
        </p>
        <Text label="Título" value={c.headline} onChange={(headline) => set({ headline })} />
        <div className="field-pair">
          {CONTACT.map(([key, label]) => (
            <Text
              key={key}
              label={label}
              value={c.contact[key] ?? ""}
              onChange={(v) => set({ contact: { ...c.contact, [key]: v || null } })}
            />
          ))}
        </div>
        <Text label="Resumo" rows={6} value={c.summary} onChange={(summary) => set({ summary })} />

        <h2>Experiência</h2>
        {c.experiences.map((x, i) => (
          <Block key={i} title={x.company || "Nova experiência"} onRemove={() => exp.remove(i)}>
            <div className="field-pair">
              <Text label="Empresa" value={x.company} onChange={(company) => exp.change(i, { company })} />
              <Text label="Cargo" value={x.role} onChange={(role) => exp.change(i, { role })} />
              <Text label="Período" hint="2024-02/2026-08" value={x.period} onChange={(period) => exp.change(i, { period })} />
            </div>
            <Bullets of={x.company} value={x.bullets} onChange={(bullets) => exp.change(i, { bullets })} />
          </Block>
        ))}
        <button
          type="button"
          onClick={() =>
            set({ experiences: [{ company: "", role: "", period: "", bullets: [newBullet()] }, ...c.experiences] })
          }
        >
          Nova experiência no topo
        </button>

        <h2>Projetos</h2>
        {c.projects.map((x, i) => (
          <Block key={i} title={x.name || "Novo projeto"} onRemove={() => proj.remove(i)}>
            <Text label="Nome" value={x.name} onChange={(v) => proj.change(i, { name: v })} />
            <div className="field-pair">
              <Text label="Contexto" value={x.context ?? ""} onChange={(context) => proj.change(i, { context: context || null })} />
              <Text label="Período" hint="2024-02/2026-08" value={x.period ?? ""} onChange={(period) => proj.change(i, { period: period || null })} />
            </div>
            <Bullets of={x.name} value={x.bullets} onChange={(bullets) => proj.change(i, { bullets })} />
          </Block>
        ))}
        <button
          type="button"
          onClick={() => set({ projects: [...c.projects, { name: "", context: null, period: null, bullets: [newBullet()] }] })}
        >
          Novo projeto
        </button>

        <h2>Habilidades e formação</h2>
        <Text label="Habilidades" hint="separe por vírgula" rows={4} value={draft.skills} onChange={(skills) => setDraft({ ...draft, skills })} />
        <Text label="Cursos" hint="um por linha" rows={6} value={draft.courses} onChange={(courses) => setDraft({ ...draft, courses })} />
        {c.education.map((x, i) => (
          <Block key={i} title={x.course || "Nova formação"} onRemove={() => edu.remove(i)}>
            <Text label="Curso" value={x.course} onChange={(course) => edu.change(i, { course })} />
            <div className="field-pair">
              <Text label="Instituição" value={x.school} onChange={(school) => edu.change(i, { school })} />
              <Text label="Período" hint="2022-08/2024-06" value={x.period ?? ""} onChange={(period) => edu.change(i, { period: period || null })} />
            </div>
          </Block>
        ))}
        <button type="button" onClick={() => set({ education: [...c.education, { school: "", course: "", period: null }] })}>
          Nova formação
        </button>

        <h2>Idiomas</h2>
        {c.languages.map((x, i) => (
          <div className="language" key={i}>
            <input aria-label={`Idioma ${i + 1}`} value={x.name} onChange={(e) => langs.change(i, { name: e.target.value })} />
            <input aria-label={`Nível ${i + 1}`} value={x.level} onChange={(e) => langs.change(i, { level: e.target.value })} />
            <button type="button" className="small" onClick={() => langs.remove(i)} aria-label={`Tirar ${x.name || "idioma"}`}>
              Tirar
            </button>
          </div>
        ))}
        <button type="button" onClick={() => set({ languages: [...c.languages, { name: "", level: "" }] })}>
          Novo idioma
        </button>

        <div className="buttons cv-save">
          <button className="primary" disabled={!changed || save.isPending}>
            Salvar CV
          </button>
          <button type="button" disabled={!changed || save.isPending} onClick={discard}>
            Descartar mudanças
          </button>
          {changed && <span className="muted">Mudanças não salvas</span>}
        </div>
      </form>
      <PreviewPane stack={stack} lang={lang} body={body} />
    </>
  );
}

const CONTACT = [
  ["phone", "Telefone"],
  ["location", "Cidade"],
  ["linkedin", "LinkedIn"],
  ["github", "GitHub"],
] as const;

function Text(props: { label: string; hint?: string; rows?: number; value: string; onChange: (v: string) => void }) {
  const { label, hint, rows, value, onChange } = props;
  return (
    <label className="field">
      <span>
        {label} {hint && <small className="muted">({hint})</small>}
      </span>
      {rows ? (
        <textarea rows={rows} value={value} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <input value={value} autoComplete="off" onChange={(e) => onChange(e.target.value)} />
      )}
    </label>
  );
}

function Block({ title, onRemove, children }: { title: string; onRemove: () => void; children: ReactNode }) {
  return (
    <section className="cv-block" aria-label={title}>
      <button type="button" className="small close" onClick={onRemove} aria-label={`Tirar ${title}`}>
        Tirar
      </button>
      <h3>{title}</h3>
      {children}
    </section>
  );
}

function Bullets({ of, value, onChange }: { of: string; value: Bullet[]; onChange: (v: Bullet[]) => void }) {
  const move = (i: number, by: number) => {
    const next = [...value];
    [next[i], next[i + by]] = [next[i + by]!, next[i]!];
    onChange(next);
  };
  return (
    <>
      <ol className="bullets">
        {value.map((b, i) => (
          <li key={b.id}>
            <textarea
              rows={3}
              aria-label={`${of}, item ${i + 1}`}
              value={b.text}
              onChange={(e) => onChange(value.map((x) => (x.id === b.id ? { ...x, text: e.target.value } : x)))}
            />
            <div className="bullet-buttons">
              <button type="button" className="small" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Subir item ${i + 1}`}>
                ↑
              </button>
              <button
                type="button"
                className="small"
                disabled={i === value.length - 1}
                onClick={() => move(i, 1)}
                aria-label={`Descer item ${i + 1}`}
              >
                ↓
              </button>
              <button type="button" className="small" onClick={() => onChange(value.filter((x) => x.id !== b.id))} aria-label={`Tirar item ${i + 1}`}>
                Tirar
              </button>
            </div>
          </li>
        ))}
      </ol>
      <button type="button" className="small" onClick={() => onChange([...value, newBullet()])}>
        Novo item
      </button>
    </>
  );
}

/** O PDF de verdade, como imagem, refeito quando você para de digitar. */
function PreviewPane({ stack, lang, body }: { stack: string; lang: string; body: string }) {
  const [shown, setShown] = useState<CvPreview | null>(null);
  const [error, setError] = useState("");
  const wait = shown ? 600 : 0;
  useEffect(() => {
    let current = true;
    const t = setTimeout(
      () =>
        api.previewCv(stack, lang, JSON.parse(body) as Cv).then(
          (preview) => {
            if (!current) return;
            setShown(preview);
            setError("");
          },
          (e: Error) => current && setError(e.message),
        ),
      wait,
    );
    return () => {
      current = false;
      clearTimeout(t);
    };
    // `wait` fica de fora: mudar a espera não pede outra prévia.
  }, [stack, lang, body]);

  return (
    <aside className="cv-preview" aria-label="Prévia do PDF">
      <p className={error ? "warn" : "muted"} aria-live="polite">
        {error || (shown ? fit(shown) : "Montando a prévia…")}
      </p>
      {shown && (
        <div className="cv-sheet">
          <img alt="Prévia do CV" src={`data:image/png;base64,${shown.image}`} />
        </div>
      )}
    </aside>
  );
}

function fit(p: CvPreview): string {
  if (p.pages > 1) return `Não coube: o PDF ficou com ${p.pages} páginas. Corte algum texto.`;
  const cut = [
    p.dropped_courses && "os cursos",
    p.trimmed_bullets && `${p.trimmed_bullets} ${p.trimmed_bullets === 1 ? "item" : "itens"} de experiência`,
  ].filter(Boolean);
  if (cut.length) return `Para caber em uma página, ficaram de fora ${cut.join(" e ")}. Corte algum texto.`;
  if (p.scale < 1) return `Cabe em uma página, com a letra em ${Math.round(p.scale * 100)}%.`;
  return "Cabe em uma página.";
}
