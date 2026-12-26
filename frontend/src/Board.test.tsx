import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, createEvent, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { BoardData, Stage, Tracking } from "./api";
import { App } from "./App";
import { ago, due } from "./format";

const LABELS: [Stage, string][] = [
  ["aplicadas", "Aplicadas"], ["resposta", "Resposta"], ["entrevista", "Entrevista"],
  ["proposta", "Proposta"], ["recusadas", "Recusadas"],
];
let stage: Stage;
let tracking: Tracking;
let posts: { path: string; body: any }[];
let fail: boolean;

const board = (): BoardData => ({
  columns: LABELS.map(([key, label]) => ({
    key, label,
    cards: key !== stage ? [] : [{
      job_id: 7, title: "Backend Python", company: "Fintech X", applied_at: null, since: "2026-01-01T12:00:00Z",
      closed: false, notes: 0, next_action: tracking.next_action, next_action_on: tracking.next_action_on,
    }],
  })),
  steps: [{ label: "Aplicadas", reached: 1, rate: null }, { label: "Resposta", reached: 0, rate: 0 }],
  sources: [{ source: "greenhouse", reached: [1, 0] }], messages_sent: 3, messages_replied: 1,
});

beforeEach(() => {
  location.hash = "#/candidaturas";
  stage = "aplicadas";
  posts = [];
  fail = false;
  tracking = {
    job_id: 7, title: "Backend Python", company: "Fintech X", company_id: 3, url: "https://x.com/7", closed: false,
    stage, applied_at: null, events: [{ at: "2026-01-01T12:00:00Z", status: "applied_manual" }], notes: [],
    next_action: null, next_action_on: null,
  };
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const reply = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
    if (init?.method === "POST") {
      const body = JSON.parse(init.body as string);
      posts.push({ path, body });
      if (fail) return reply({ detail: "banco ocupado" }, 500);
      if (path.includes("/stage")) stage = body.to;
      if (path.endsWith("/next")) tracking = { ...tracking, next_action: body.text || null, next_action_on: body.on };
      if (path.endsWith("/notes"))
        tracking = { ...tracking, notes: [{ id: 1, at: "2026-01-02T12:00:00Z", text: body.text }] };
      return reply({ ...tracking, stage });
    }
    if (path.startsWith("/api/contacts")) return reply({ total: 0, items: [] });
    if (path === "/api/board") return reply(board());
    if (path === "/api/jobs/7/tracking") return reply({ ...tracking, stage });
    return reply({ id: 1, running: false, counters: {}, errors: [], can_start: true, can_stop: true, awaiting_score: 0 });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function start() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <App />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
const column = (name: string) => screen.findByRole("region", { name });
async function dragTo(name: string) {
  const card = await screen.findByRole("link", { name: /Backend Python/ });
  const event = createEvent.dragStart(card);
  Object.defineProperty(event, "dataTransfer", { value: {} });
  fireEvent(card, event);
  fireEvent.dragOver(await column(name));
  fireEvent.drop(await column(name));
}

test("arrastar move a candidatura e z desfaz", async () => {
  const user = start();
  await dragTo("Entrevista");
  await waitFor(async () => expect(within(await column("Entrevista")).getByText("Backend Python")).toBeTruthy());
  await screen.findByText("Fintech X: Entrevista");
  await user.keyboard("z");
  await waitFor(() => expect(posts).toEqual([
    { path: "/api/jobs/7/stage", body: { to: "entrevista" } },
    { path: "/api/jobs/7/stage/undo", body: { to: "aplicadas" } },
  ]));
  await waitFor(async () => expect(within(await column("Aplicadas")).getByText("Backend Python")).toBeTruthy());
});

test("soltar na mesma coluna não grava nada", async () => {
  start();
  await dragTo("Aplicadas");
  expect(posts).toEqual([]);
});

test("se não gravar, o cartão volta e o motivo aparece", async () => {
  start();
  fail = true;
  await dragTo("Proposta");
  await screen.findByText(/banco ocupado/);
  await waitFor(async () => expect(within(await column("Aplicadas")).getByText("Backend Python")).toBeTruthy());
});

test("cobra depois de uma semana sem resposta, até ter próxima ação", async () => {
  const user = start();
  await screen.findByText(/hora de cobrar/);
  await user.click(screen.getByRole("link", { name: /Backend Python/ }));
  await user.type(await screen.findByLabelText("Próxima ação"), "Mandar mensagem{Enter}");
  await waitFor(() => expect(posts[0]).toMatchObject({ path: "/api/jobs/7/next", body: { text: "Mandar mensagem", on: null } }));
  await waitFor(() => expect(screen.queryByText(/hora de cobrar/)).toBeNull());
});

test("no painel, muda a etapa sem arrastar, anota e Esc fecha", async () => {
  const user = start();
  await user.click(await screen.findByRole("link", { name: /Backend Python/ }));
  await user.selectOptions(await screen.findByLabelText("Etapa"), "resposta");
  await waitFor(() => expect(posts[0]!.body.to).toBe("resposta"));
  const note = screen.getByLabelText("Nova anotação");
  await user.type(note, "Falei com o RH");
  await user.click(screen.getByRole("button", { name: "Anotar" }));
  await screen.findByText("Falei com o RH");
  await waitFor(() => expect((note as HTMLTextAreaElement).value).toBe(""));
  await user.click(screen.getByRole("heading", { level: 1 }));
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("complementary", { name: "Candidatura" })).toBeNull());
});

test("prazos contam dias do calendário", () => {
  const now = new Date(2026, 11, 25, 23, 30);
  expect(due("2026-12-25", now)).toEqual({ text: "hoje", now: true });
  expect(due("2026-12-26", now)).toEqual({ text: "amanhã", now: false });
  expect(due("2026-12-23", now)).toEqual({ text: "venceu há 2 dias", now: true });
  expect(ago(new Date(2026, 11, 24, 23, 50).toISOString(), now)).toBe("ontem");
});
