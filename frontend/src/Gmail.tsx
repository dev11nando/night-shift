import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { api } from "./api";
import type { Notify } from "./App";

export const useGmail = () => useQuery({ queryKey: ["gmail"], queryFn: api.gmail, retry: false });

const Out = ({ href, children }: { href: string; children: string }) => (
  <a href={href} target="_blank" rel="noopener">
    {children}
  </a>
);

/** Ligar e desligar o Gmail, em Meu perfil. */
export function GmailSetup({ notify }: { notify: Notify }) {
  const client = useQueryClient();
  const file = useRef<HTMLInputElement>(null);
  const { data } = useGmail();
  const refresh = () => client.invalidateQueries({ queryKey: ["gmail"] });
  const load = useMutation({
    mutationFn: async (f: File) => api.gmailClient(await f.text()),
    onSuccess: () => notify("Arquivo guardado. Agora é só ligar"),
    onError: (e) => notify(`Não guardei: ${e.message}`),
    onSettled: refresh,
  });
  const connect = useMutation({
    mutationFn: api.connectGmail,
    onSuccess: (r) => location.assign(r.url),
    onError: (e) => notify(`Não liguei: ${e.message}`),
  });
  const off = useMutation({
    mutationFn: api.disconnectGmail,
    onSuccess: () => notify("Gmail desligado"),
    onError: (e) => notify(`Não desliguei: ${e.message}`),
    onSettled: refresh,
  });
  if (!data) return null;
  return (
    <section>
      <h2>Gmail</h2>
      {data.error && <p className="notice bad">{data.error}</p>}
      {data.connected ? (
        <>
          <p>Ligado{data.email && ` em ${data.email}`}.</p>
          <p className="muted">
            Cada e-mail só sai quando você confirma. O sistema lê apenas as respostas dos e-mails que saíram daqui.
          </p>
          <button
            disabled={off.isPending}
            onClick={() => window.confirm("Desligar o Gmail e apagar o acesso deste computador?") && off.mutate()}
          >
            Desligar o Gmail
          </button>
        </>
      ) : (
        <>
          <p className="muted">
            Ligado, o e-mail sai com o CV anexado e a resposta aparece aqui. A autorização é feita uma vez, na sua conta.
          </p>
          <details open={!data.configured}>
            <summary>Preparar no Google (só uma vez)</summary>
            <ol>
              <li>
                Abra o <Out href="https://console.cloud.google.com/auth/overview/personal">Google Cloud no modo pessoal</Out>{" "}
                com a conta que envia os e-mails e crie um projeto. No modo pessoal só você usa, sem verificação.
              </li>
              <li>
                Ative a <Out href="https://console.cloud.google.com/apis/library/gmail.googleapis.com">Gmail API</Out> nesse
                projeto.
              </li>
              <li>
                Em <Out href="https://console.cloud.google.com/auth/clients">Clientes</Out>, crie um do tipo “App para
                computador” e baixe o JSON.
              </li>
              <li>Escolha o arquivo aqui. Ele fica só neste computador, fora do git.</li>
            </ol>
          </details>
          <input
            ref={file}
            type="file"
            accept=".json"
            hidden
            aria-label="Arquivo do Google Cloud"
            onChange={(e) => {
              const chosen = e.target.files?.[0];
              if (chosen) load.mutate(chosen);
              e.target.value = "";
            }}
          />
          <div className="buttons">
            {data.configured && (
              <button className="primary" disabled={connect.isPending} onClick={() => connect.mutate()}>
                Ligar o Gmail
              </button>
            )}
            <button disabled={load.isPending} onClick={() => file.current?.click()}>
              {data.configured ? "Trocar arquivo" : "Escolher arquivo"}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
