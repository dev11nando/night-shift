import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

let posts: string[];
const replies: Record<string, unknown> = {
  "/api/pending": { applications: 2, messages: 0 },
  "/api/run": { id: null, running: false, counters: {}, errors: [], can_start: false, can_stop: false, awaiting_score: 0 },
  "/api/engine": { running: false, item: null, stages: [], elapsed: null, remaining: null, log: [], recent: [], history: [] },
  "/api/system": { schedule: "desligada", can_turn_off: true },
  "/api/system/off": { report: ["busca automática desligada"] },
  "/api/market": {
    buckets: [{ level: "pleno", contract: "clt", count: 2, median_min: 7000, median_max: null }],
    jobs: [
      { id: 1, title: "Dev", company: "X", url: "javascript:alert(1)", level: null, contract: null, salary_min: 6000, salary_max: null },
    ],
  },
};

beforeEach(() => {
  posts = [];
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") posts.push(path);
    return new Response(JSON.stringify(replies[path]));
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function start(hash: string) {
  location.hash = hash;
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <App />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

test("o menu mostra só o que espera por você", async () => {
  start("#/mercado");
  expect((await screen.findByTitle("2 pedem sua ação")).textContent).toBe("2");
  expect(screen.queryByTitle(/prontas para enviar/)).toBeNull();
});

test("mercado mostra a mediana e não abre link estranho", async () => {
  start("#/mercado");
  await screen.findByRole("heading", { name: "Mercado" });
  screen.getByText("R$ 7.000");
  screen.getByText("Pleno");
  expect(screen.queryByRole("link", { name: "Dev" })).toBeNull();
});

test("desligar pede confirmação e troca a tela pelo relatório", async () => {
  const confirm = vi.fn(() => false);
  vi.stubGlobal("confirm", confirm);
  const user = start("#/motor");
  await screen.findByText("Busca automática: desligada");
  await user.click(screen.getByRole("button", { name: "Desligar tudo" }));
  expect(posts).toEqual([]);
  confirm.mockReturnValue(true);
  await user.click(screen.getByRole("button", { name: "Desligar tudo" }));
  await screen.findByRole("heading", { name: "night-shift desligado" });
  screen.getByText("busca automática desligada");
  expect(posts).toEqual(["/api/system/off"]);
  expect(screen.queryByRole("navigation")).toBeNull();
});
