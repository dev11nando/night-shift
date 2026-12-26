import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

const preferences = {
  levels: ["pleno", "junior"], work_models: ["remoto"], contracts: ["clt", "pj"], locations: ["São Paulo"],
  salary: { pleno: { clt_min: 6000, pj_min: null } }, title_keywords: ["python"], keywords: [], blocked_keywords: ["php"],
  stack_levels: { java: ["junior"] }, gupy_search_terms: ["python"],
};
let posts: { path: string; body: any }[];

beforeEach(() => {
  location.hash = "#/perfil";
  posts = [];
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const reply = (data: unknown) => new Response(JSON.stringify(data));
    if (init?.method === "POST") {
      const body = JSON.parse(init.body as string);
      posts.push({ path, body });
      return reply(path.endsWith("/preferences") ? { preferences: body, back: 3, cut: 0 } : { message: "Salva: Visto" });
    }
    if (path.startsWith("/api/contacts")) return reply({ total: 0, items: [] });
    if (path === "/api/profile") return reply({ name: "Ana", preferences, cvs: [{ stack: "ia", lang: "en", name: "cv_1.pdf", editable: true }] });
    if (path === "/api/answers")
      return reply({
        topics: [
          { key: "visa", label: "Precisa de visto?", help: "", options: [{ value: "nao", label: "Não" }], value: "", known: "" },
          { key: "salary", label: "Salário atual", help: "", options: null, value: "", known: "6000" },
        ],
        specific: [{ key: "q:kafka", label: "Kafka?", value: "Sim" }],
      });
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

test("mostra o que falta responder e salva ao escolher", async () => {
  const user = start();
  await screen.findByText("Falta responder (1)");
  await user.selectOptions(screen.getByLabelText("Precisa de visto?"), "nao");
  await waitFor(() => expect(posts).toEqual([{ path: "/api/answers", body: { key: "visa", label: "", topic: "", value: "nao" } }]));
});

test("resposta de texto só salva se mudou", async () => {
  const user = start();
  const input = await screen.findByLabelText("Kafka?");
  await user.click(input);
  await user.tab();
  expect(posts).toEqual([]);
  await user.clear(input);
  await user.type(input, "Não{Enter}");
  await waitFor(() => expect(posts).toHaveLength(1));
  expect(posts[0]!.body).toMatchObject({ key: "q:kafka", label: "Kafka?", value: "Não" });
});

test("preferências: só salva se mudou, e diz o efeito nas vagas", async () => {
  const user = start();
  const button = await screen.findByRole<HTMLButtonElement>("button", { name: "Salvar preferências" });
  expect(button.disabled).toBe(true);
  const blocked = screen.getByLabelText("Corta se o título tiver");
  await user.clear(blocked);
  await user.type(blocked, "php, ruby,, ");
  await user.type(screen.getByLabelText("Júnior CLT"), "3500");
  await user.click(button);
  await screen.findByText("Preferências salvas: 3 vaga(s) voltaram");
  expect(posts[0]!.body).toMatchObject({
    blocked_keywords: ["php", "ruby"],
    salary: { junior: { clt_min: 3500, pj_min: null }, pleno: { clt_min: 6000, pj_min: null } },
    stack_levels: { java: ["junior"] },
  });
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: "Salvar preferências" }).disabled).toBe(true));
});

test("não deixa salvar sem nenhum modelo de trabalho", async () => {
  const user = start();
  await user.click(await screen.findByLabelText("Remoto"));
  await screen.findByText(/ao menos um modelo/);
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Salvar preferências" }).disabled).toBe(true);
});
