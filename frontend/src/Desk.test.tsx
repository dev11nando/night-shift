import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { JobDetail } from "./api";
import { App } from "./App";
import { safeUrl, snoozeOptions } from "./format";

const job = (id: number, title: string, url = `https://example.com/${id}`): JobDetail => ({
  id, title, url, company_id: null, company: "Empresa", source: "greenhouse", stack: "python", level: null,
  work_model: null, contract: null, location: null, salary_min: null, salary_max: null,
  score: 90 - id, alerts: 0, status: "queued", snoozed_until: null, closed: false,
  rationale: "Combina", red_flags: [], description: "Texto", letter: null, letter_subject: null, apply: null, cv_name: "cv.pdf",
  has_form: id === 1, applied_at: null,
});

let queue: JobDetail[];
let posts: { path: string; body: any; header: string | null }[];
let failNext: boolean;
const open = vi.fn();

beforeEach(() => {
  location.hash = "";
  queue = [job(1, "Vaga um"), job(2, "Vaga dois"), job(3, "Vaga três")];
  const all = [...queue];
  posts = [];
  failNext = false;
  open.mockReset();
  vi.stubGlobal("open", open);
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const reply = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
    const counts = { fila: queue.length, conferir: 0, adiadas: 0, aplicadas: 0, descartadas: 0, awaiting_score: 4 };
    if (init?.method === "POST") {
      const body = JSON.parse(init.body as string);
      posts.push({ path, body, header: new Headers(init.headers).get("X-Night-Shift") });
      if (failNext) return reply({ detail: "banco ocupado" }, 500);
      const id = Number(path.split("/")[3]);
      if (body.action === "undo") queue = all.filter((j) => j.id === id || queue.includes(j));
      else if (body.action) queue = queue.filter((j) => j.id !== id);
      return reply(body.action ? counts : { message: "Salva: resposta" });
    }
    if (path.startsWith("/api/contacts")) return reply({ total: 0, items: [] });
    if (path.startsWith("/api/desk")) return reply({ jobs: queue, counts });
    if (path.startsWith("/api/run"))
      return reply({ id: 1, running: false, stage: null, item: null, status: "success", counters: {}, errors: [], finished_at: null, can_start: true, can_stop: true, awaiting_score: 4 });
    if (path.endsWith("/form"))
      return reply([
        { label: "Nome", required: true, kind: "ok", value: "Ana", options: null, key: "q:nome", topic: null },
        { label: "CPF", required: true, kind: "sensitive", value: null, options: null, key: "q:cpf", topic: null },
        { label: "Kafka?", required: true, kind: "missing", value: null, options: null, key: "q:kafka", topic: null },
      ]);
    return reply(all.find((j) => path === `/api/jobs/${j.id}`));
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function start(first = "Vaga um") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
  await heading(first);
  return userEvent.setup();
}
const heading = (name: string) => screen.findByRole("heading", { level: 1, name });

test("abrir a vaga não marca como enviada; só o Já enviei marca", async () => {
  const user = await start();
  await user.keyboard("1");
  expect(open).toHaveBeenCalledWith("https://example.com/1", "_blank", "noopener");
  expect(posts).toEqual([]);
  await user.keyboard("e");
  await heading("Vaga dois");
  expect(posts[0]).toMatchObject({ path: "/api/jobs/1/decision", body: { action: "applied" }, header: "1" });
});

test("descarta, avança e desfaz pelo teclado", async () => {
  const user = await start();
  await user.keyboard("j");
  await heading("Vaga dois");
  await user.keyboard("2");
  await heading("Vaga três");
  await screen.findByText(/Descartada: Vaga dois/);
  await user.keyboard("z");
  await heading("Vaga dois");
  expect(posts.map((p) => p.body.action)).toEqual(["discard", "undo"]);
});

test("adia escolhendo o dia e Esc cancela", async () => {
  const user = await start();
  await user.keyboard("h");
  expect(screen.getByRole("group", { name: "Adiar até" })).toBeTruthy();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("group", { name: "Adiar até" })).toBeNull();
  await user.keyboard("ha");
  await heading("Vaga dois");
  expect(posts[0]!.body.action).toBe("snooze");
  expect(new Date(posts[0]!.body.until).getTime()).toBeGreaterThan(Date.now());
});

test("se a decisão falhar, a vaga volta e o motivo aparece", async () => {
  const user = await start();
  failNext = true;
  await user.keyboard("2");
  await screen.findByText(/banco ocupado/);
  await heading("Vaga um");
});

test("link de vaga fora da lista abre e decide aquela vaga, não a primeira", async () => {
  queue = queue.filter((j) => j.id !== 3);
  location.hash = "#/vaga/3";
  const user = await start("Vaga três");
  await user.keyboard("2");
  await heading("Vaga um");
  expect(posts.map((p) => p.path)).toEqual(["/api/jobs/3/decision"]);
});

test("digitar na busca ou numa resposta não aciona atalhos", async () => {
  const user = await start();
  await user.type(screen.getByRole("searchbox"), "2eh");
  await user.type(await screen.findByRole("textbox", { name: "Kafka?" }), "e2{Enter}");
  await waitFor(() => expect(posts).toHaveLength(1));
  expect(posts[0]).toMatchObject({ path: "/api/answers", body: { key: "q:kafka", value: "e2" } });
});

test("campo pessoal não tem onde digitar nem copiar", async () => {
  await start();
  const row = (await screen.findByText("CPF")).closest("li")!;
  expect(within(row).getByText("Só você responde")).toBeTruthy();
  expect(within(row).queryByRole("textbox")).toBeNull();
  expect(within(row).queryByRole("button")).toBeNull();
});

test("segunda é sempre a próxima, e link estranho não abre", () => {
  const monday = snoozeOptions(new Date(2026, 11, 28, 10)).find((o) => o.key === "s")!.until;
  expect([monday.getDate(), monday.getMonth(), monday.getHours()]).toEqual([4, 0, 8]);
  const fromSunday = snoozeOptions(new Date(2026, 11, 27, 10)).find((o) => o.key === "s")!.until;
  expect(fromSunday.getDate()).toBe(28);
  expect(safeUrl("javascript:alert(1)")).toBeNull();
  expect(safeUrl("https://x.com/a")).toBe("https://x.com/a");
});
