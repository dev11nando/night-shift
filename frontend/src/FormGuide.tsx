import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type FormRow } from "./api";

interface Props {
  jobId: number;
  notify: (text: string) => void;
}

const ORDER = { missing: 0, ok: 1, file: 2, sensitive: 3 };

export function FormGuide({ jobId, notify }: Props) {
  const form = useQuery({
    queryKey: ["form", jobId],
    queryFn: () => api.form(jobId),
    staleTime: 5 * 60_000,
  });
  if (form.isPending) return <p className="muted">Lendo as perguntas do formulário…</p>;
  if (form.isError) return <p className="notice bad">{form.error.message}</p>;

  // Primeiro o que falta e é obrigatório; o resto na ordem do formulário.
  const rows = [...form.data].sort(
    (a, b) => ORDER[a.kind] - ORDER[b.kind] || Number(b.required) - Number(a.required),
  );
  const count = (kind: FormRow["kind"]) => rows.filter((r) => r.kind === kind).length;
  const missing = rows.filter((r) => r.kind === "missing" && r.required).length;
  return (
    <section>
      <h2>Formulário</h2>
      <p className="muted">
        {count("ok")} respondidas,{" "}
        {missing > 0 && <strong className="warn">{missing} obrigatórias sem resposta, </strong>}
        {count("sensitive")} só você responde
      </p>
      <ul className="form-rows">
        {rows.map((r, i) => (
          <li key={`${r.key}-${i}`}>
            <span className="question">
              {r.label}
              {r.required && <span className="warn"> (obrigatória)</span>}
            </span>
            <Answer row={r} jobId={jobId} notify={notify} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function Answer({ row, jobId, notify }: Props & { row: FormRow }) {
  const client = useQueryClient();
  const [text, setText] = useState("");
  const save = useMutation({
    mutationFn: (value: string) => api.answer(row, value),
    onSuccess: (r) => {
      notify(r.message);
      // Uma resposta geral vale também para as outras vagas.
      client.invalidateQueries({ queryKey: ["form"], refetchType: "none" });
      client.invalidateQueries({ queryKey: ["form", jobId] });
    },
    onError: (e) => notify(e.message),
  });

  if (row.kind === "sensitive") return <span className="muted">Só você responde</span>;
  if (row.kind === "file") return <span className="muted">Anexe o arquivo</span>;
  if (row.kind === "ok") {
    const copy = async () => {
      try {
        await navigator.clipboard.writeText(row.value!);
        notify("Resposta copiada");
      } catch {
        notify("Não consegui copiar. Selecione o texto.");
      }
    };
    return (
      <span className="answer">
        <span className="answer-text">{row.value}</span>
        <button className="small" onClick={copy} aria-label={`Copiar: ${row.label}`}>
          Copiar
        </button>
      </span>
    );
  }
  if (row.options && row.options.length <= 40) {
    return (
      <select
        aria-label={row.label}
        value=""
        disabled={save.isPending}
        onChange={(e) => e.target.value && save.mutate(e.target.value)}
      >
        <option value="">Escolher e salvar…</option>
        {row.options.map((o) => (
          <option key={o}>{o}</option>
        ))}
      </select>
    );
  }
  return (
    <form
      className="answer"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim()) save.mutate(text.trim());
      }}
    >
      <input
        aria-label={row.label}
        placeholder="Sua resposta"
        autoComplete="off"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <button className="small" disabled={save.isPending}>
        Salvar
      </button>
    </form>
  );
}
