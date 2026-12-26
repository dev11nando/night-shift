import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Message } from "./api";
import { App } from "./App";

const message = (id: number, company: string, to: string | null = "vagas@x.com"): Message => ({
  id, company, to, company_id: id, about: null, contact_source: null, linkedin_url: "https://l.com",
  subject: "Backend Python", body: "Sou Ana.\n\nAtenciosamente", status: "draft",
  created_at: "2026-01-01T12:00:00Z", sent_at: null, gmail_draft: false, gmail_thread: null, reply: null,
});
let all: Message[];
let posts: { path: string; body: any }[];
let fail: string;
const open = vi.fn();

beforeEach(() => {
  location.hash = "#/mensagens";
  all = [message(1, "Alfa"), message(2, "Beta & Cia"), message(3, "Gama", null)];
  posts = [];
  fail = "";
  open.mockReset();
  vi.stubGlobal("open", open);
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const reply = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
    if (init?.method === "POST") {
      const body = JSON.parse(init.body as string);
      posts.push({ path, body });
      if (fail && path.endsWith(fail)) return reply({ detail: "e-mail inválido" }, 422);
      const m = all.find((x) => x.id === Number(path.split("/")[3]))!;
      if (body.action) m.status = { sent: "sent", discard: "discarded", undo: "draft", replied: "replied" }[body.action as string]!;
      else Object.assign(m, body);
      return reply(m);
    }
    if (path.startsWith("/api/messages")) {
      const view = new URL(path, "http://x").searchParams.get("view");
      const items = all.filter((m) =>
        view === "prontas" ? m.status === "draft" && m.to : view === "sem-email" ? m.status === "draft" && !m.to : m.status === "sent",
      );
      return reply({ items: items.map((m) => ({ ...m })), counts: { prontas: 2, "sem-email": 1, enviadas: 0, descartadas: 0 }, cv_name: "cv_1.pdf" });
    }
    return reply({ id: 1, running: false, counters: {}, errors: [], can_start: true, can_stop: true, awaiting_score: 0 });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function start(company = "Alfa") {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <App />
    </QueryClientProvider>,
  );
  await heading(company);
  return userEvent.setup();
}
const heading = (name: string) => screen.findByRole("heading", { level: 1, name });

test("abrir no Gmail leva o texto da tela e não marca como enviada", async () => {
  const user = await start();
  await user.type(screen.getByLabelText("Assunto"), " & IA");
  await user.click(screen.getByRole("button", { name: /Abrir no Gmail/ }));
  const url = new URL(open.mock.calls[0]![0]);
  expect(url.host).toBe("mail.google.com");
  expect(url.searchParams.get("su")).toBe("Backend Python & IA");
  expect(url.searchParams.get("body")).toBe("Sou Ana.\n\nAtenciosamente");
  await waitFor(() => expect(posts.map((p) => p.path)).toEqual(["/api/messages/1"]));
});

test("já enviei guarda o texto antes de marcar, avança e z desfaz", async () => {
  const user = await start();
  await user.type(screen.getByLabelText("Mensagem"), "!");
  await user.click(screen.getByRole("button", { name: /Já enviei/ }));
  await heading("Beta & Cia");
  await user.keyboard("z");
  await waitFor(() => expect(posts.map((p) => p.body.action ?? "texto")).toEqual(["texto", "sent", "undo"]));
});

test("se o texto não salvar, não marca como enviada", async () => {
  const user = await start();
  fail = "/messages/1";
  await user.type(screen.getByLabelText("Mensagem"), "!");
  await user.click(screen.getByRole("button", { name: /Já enviei/ }));
  await screen.findByText(/e-mail inválido/);
  expect(posts).toHaveLength(1);
  expect(screen.getByLabelText<HTMLTextAreaElement>("Mensagem").value).toMatch(/!$/);
});

test("escrever não aciona atalhos, e trocar de mensagem não perde o texto", async () => {
  const user = await start();
  await user.type(screen.getByLabelText("Mensagem"), " e2z1j");
  expect(posts).toEqual([]);
  expect(open).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: /Beta/ }));
  await heading("Beta & Cia");
  await user.click(screen.getByRole("button", { name: /Alfa/ }));
  expect(screen.getByLabelText<HTMLTextAreaElement>("Mensagem").value).toMatch(/ e2z1j$/);
});

test("sem e-mail não abre o Gmail até você preencher", async () => {
  location.hash = "#/mensagens/sem-email/3";
  const user = await start("Gama");
  const gmail = screen.getByRole<HTMLButtonElement>("button", { name: /Abrir no Gmail/ });
  expect(gmail.disabled).toBe(true);
  await user.type(screen.getByLabelText("Para"), "rh@gama.com");
  expect(gmail.disabled).toBe(false);
});
