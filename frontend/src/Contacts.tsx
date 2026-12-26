import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { api } from "./api";
import type { Notify } from "./App";
import { safeUrl } from "./format";

/** Quem você conhece na empresa. Sem ninguém: não mostra nada, ou o motivo com `explain`. */
export function Contacts({ company, explain = false }: { company: string; explain?: boolean }) {
  const { data } = useQuery({ queryKey: ["contacts", company], queryFn: () => api.contacts(company) });
  if (!data || (data.items.length === 0 && !explain)) return null;
  return (
    <>
      <h2>Quem você conhece aqui</h2>
      {data.items.length === 0 && (
        <p className="muted">
          {data.total > 0 ? (
            "Nenhum contato seu do LinkedIn nesta empresa."
          ) : (
            <>
              Traga seus contatos do LinkedIn em <a href="#/perfil">Meu perfil</a> para saber a quem pedir indicação.
            </>
          )}
        </p>
      )}
      <ul className="plain">
        {data.items.map((c) => {
          const url = c.url && safeUrl(c.url);
          return (
            <li key={c.id}>
              {url ? (
                <a href={url} target="_blank" rel="noopener">
                  {c.name}
                </a>
              ) : (
                c.name
              )}
              <span className="muted">{[c.position, c.company].filter(Boolean).join(", ")}</span>
            </li>
          );
        })}
      </ul>
    </>
  );
}

const counted = (n: number) => (n === 1 ? "1 contato importado" : `${n} contatos importados`);

export function ContactsImport({ notify }: { notify: Notify }) {
  const client = useQueryClient();
  const file = useRef<HTMLInputElement>(null);
  const { data } = useQuery({ queryKey: ["contacts", ""], queryFn: () => api.contacts("") });
  const done = (text: string) => {
    client.invalidateQueries({ queryKey: ["contacts"] });
    notify(text);
  };
  const load = useMutation({
    mutationFn: async (f: File) => api.importContacts(await f.text()),
    onSuccess: (r) => done(counted(r.total)),
    onError: (e) => notify(`Não importei: ${e.message}`),
  });
  const clear = useMutation({
    mutationFn: api.clearContacts,
    onSuccess: () => done("Contatos apagados"),
    onError: (e) => notify(`Não apaguei: ${e.message}`),
  });
  const total = data?.total ?? 0;
  return (
    <section>
      <h2>Contatos do LinkedIn</h2>
      <p className="muted">
        Mostram quem você conhece em cada empresa, para pedir indicação. Ficam só neste computador, e o e-mail deles é
        ignorado.
      </p>
      <details>
        <summary>Como pegar o arquivo</summary>
        <ol>
          <li>
            No LinkedIn, abra{" "}
            <a href="https://www.linkedin.com/mypreferences/d/download-my-data" target="_blank" rel="noopener">
              Obter uma cópia dos seus dados
            </a>{" "}
            e peça só as conexões.
          </li>
          <li>Quando o e-mail deles chegar, baixe e extraia o arquivo.</li>
          <li>Escolha aqui o Connections.csv.</li>
        </ol>
      </details>
      {total > 0 && <p>{counted(total)}.</p>}
      <input
        ref={file}
        type="file"
        accept=".csv"
        hidden
        aria-label="Arquivo Connections.csv"
        onChange={(e) => {
          const chosen = e.target.files?.[0];
          if (chosen) load.mutate(chosen);
          e.target.value = "";
        }}
      />
      <div className="buttons">
        <button disabled={load.isPending} onClick={() => file.current?.click()}>
          {load.isPending ? "Importando…" : total ? "Trocar arquivo" : "Escolher arquivo"}
        </button>
        {total > 0 && (
          <button
            disabled={clear.isPending}
            onClick={() => window.confirm("Apagar os contatos importados deste computador?") && clear.mutate()}
          >
            Apagar contatos
          </button>
        )}
      </div>
    </section>
  );
}
