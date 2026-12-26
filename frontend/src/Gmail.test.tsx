import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Message } from "./api";
import { App } from "./App";

let message: Message;
let posts: { path: string; body: any }[];
let gmail: { configured: boolean; connected: boolean; email: string | null; error: string | null };
let failSend: boolean;
let replies: number;
const open = vi.fn();

beforeEach(() => {
  posts = [];
  failSend = false;
  replies = 0;
  open.mockReset();
  gmail = { configured: true, connected: true, email: "eu@gmail.com", error: null };
  message = {
    id: 1, company_id: 1, company: "Alfa", about: null, to: "vagas@x.com", contact_source: null, linkedin_url: "https://l.com",
    subject: "Backend", body: "Sou Ana.", status: "draft", created_at: "2026-01-01T12:00:00Z", sent_at: null,
    gmail_draft: false, gmail_thread: null, reply: null,
  };
  vi.stubGlobal("open", open);
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const reply = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
    if (path.startsWith("/api/gmail/check")) {
      const now = replies;
      replies = 0; // o servidor avisa de cada resposta uma vez só
      return reply({ replies: now, sent: 0, bounced: 0 });
    }
    if (init?.method === "POST") {
      const body = JSON.parse(init.body as string);
      posts.push({ path, body });
      if (path.endsWith("/send")) {
        if (failSend) return reply({ detail: "o e-mail não saiu" }, 409);
        message = { ...message, status: "sent", sent_at: "2026-01-02T12:00:00Z", gmail_thread: "t1" };
      } else if (path.endsWith("/draft")) message = { ...message, gmail_draft: true, gmail_thread: "t1" };
      else if (path === "/api/messages/1") message = { ...message, ...body };
      return reply(message);
    }
    if (path === "/api/gmail") return reply(gmail);
    if (path === "/api/market") return reply({ buckets: [], jobs: [] });
    if (path.startsWith("/api/messages")) {
      const drafts = path.endsWith("prontas");
      const items = drafts === (message.status === "draft") ? [message] : [];
      return reply({ items, counts: { prontas: 1, "sem-email": 0, enviadas: 0, descartadas: 0 }, cv_name: "cv_1.pdf" });
    }
    if (path === "/api/pending") return reply({ applications: 0, messages: 0 });
    return reply({ id: 1, running: false, counters: {}, errors: [], can_start: true, can_stop: true, awaiting_score: 0 });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function start(hash = "#/mensagens") {
  location.hash = hash;
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <App />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
const sends = () => posts.filter((p) => p.path.endsWith("/send"));

test("a tecla 1 só pede confirmação; quem envia é o botão, com o texto da tela", async () => {
  const user = start();
  await user.type(await screen.findByLabelText("Mensagem"), " Oi");
  await screen.findByRole("button", { name: /^Enviar/ });
  (document.activeElement as HTMLElement).blur();
  await user.keyboard("1");
  await screen.findByText("vagas@x.com");
  screen.getByText(/pela conta eu@gmail.com, com cv_1.pdf anexado/);
  await user.keyboard("1{Enter}");
  expect(posts).toEqual([]);
  await user.click(screen.getByRole("button", { name: "Enviar agora" }));
  await screen.findByText("Enviada: Alfa");
  const text = { to: "vagas@x.com", subject: "Backend", body: "Sou Ana. Oi" };
  expect(posts).toEqual([
    { path: "/api/messages/1", body: text },
    { path: "/api/messages/1/send", body: text },
  ]);
  expect(screen.queryByRole("button", { name: /Desfazer/ })).toBeNull();
  expect(open).not.toHaveBeenCalled();
});

test("cancelar não envia, e uma falha diz o motivo", async () => {
  const user = start();
  await user.click(await screen.findByRole("button", { name: /^Enviar/ }));
  await user.click(screen.getByRole("button", { name: "Cancelar" }));
  expect(posts).toEqual([]);
  failSend = true;
  await user.click(screen.getByRole("button", { name: /^Enviar/ }));
  await user.click(screen.getByRole("button", { name: "Enviar agora" }));
  await screen.findByText(/Não enviei: o e-mail não saiu/);
  expect(sends()).toHaveLength(1);
});

test("rascunho não envia", async () => {
  const user = start();
  await user.click(await screen.findByRole("button", { name: "Criar rascunho no Gmail" }));
  await screen.findByRole("button", { name: "Atualizar rascunho no Gmail" });
  expect(posts.map((p) => p.path)).toEqual(["/api/messages/1/draft"]);
});

test("a resposta aparece, e o que saiu pelo Gmail não volta para a fila", async () => {
  message = {
    ...message, status: "sent", sent_at: "2026-01-02T12:00:00Z", gmail_thread: "t1",
    reply: { at: "2026-01-03T12:00:00Z", kind: "bounce", sender: "mailer-daemon@google.com", text: "Endereço não existe" },
  };
  start("#/mensagens/enviadas/1");
  await screen.findByRole("heading", { name: "O e-mail não chegou" });
  screen.getByText("Endereço não existe");
  expect(screen.queryByRole("button", { name: "Voltar para enviar" })).toBeNull();
});

test("avisa da resposta uma vez, mesmo saindo e voltando para a tela", async () => {
  replies = 1;
  const user = start();
  await screen.findByText("Chegou uma resposta");
  await user.click(await screen.findByRole("button", { name: "Criar rascunho no Gmail" }));
  await screen.findByText(/Rascunho com o CV criado/);
  await user.click(screen.getByRole("link", { name: "Mercado" }));
  await user.click(screen.getByRole("link", { name: "Mensagens" }));
  await screen.findByRole("button", { name: /^Enviar/ });
  expect(screen.queryByText("Chegou uma resposta")).toBeNull();
});

test("desligado, tudo segue como antes e o caminho para ligar aparece", async () => {
  gmail = { configured: false, connected: false, email: null, error: null };
  const user = start();
  await screen.findByRole("link", { name: "Ligar o Gmail para enviar daqui" });
  await user.click(screen.getByRole("button", { name: /Abrir no Gmail/ }));
  await waitFor(() => expect(open).toHaveBeenCalled());
  expect(sends()).toEqual([]);
});
