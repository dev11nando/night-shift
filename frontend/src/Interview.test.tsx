import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { ContactsData, InterviewData } from "./api";
import { App } from "./App";

let interview: InterviewData;
let contacts: ContactsData;
let posts: { path: string; body: any; keepalive?: boolean }[];
let fail: boolean;
const prep: InterviewData["prep"] = {
  focus: "Backend com filas.",
  topics: [
    { name: "Python", evidence: ["APIs em Python."], review: "asyncio" },
    { name: "Kafka", evidence: [], review: "Tópicos e partições." },
  ],
  questions: [{ question: "Como você escala uma API?", evidence: ["APIs em Python."], tip: "Fale de cache." }],
  ask: ["Como é o plantão?"],
};

beforeEach(() => {
  posts = [];
  fail = false;
  interview = { title: "Backend", company: "Fintech X", url: "https://x.com/7", prep: null, created_at: null, working: false, can_write: true };
  contacts = {
    total: 1,
    items: [{ id: 1, name: "Bia Lima", company: "Fintech X SA", position: "Tech lead", url: "https://www.linkedin.com/in/bia", connected_on: null }],
  };
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const reply = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
    if (init?.method === "POST") {
      posts.push({ path, body: JSON.parse(init.body as string), keepalive: init.keepalive });
      if (fail) return reply({ detail: "limite do plano" }, 503);
      if (path === "/api/contacts") return reply({ total: 2 });
      return reply((interview = { ...interview, prep, created_at: "2026-12-26T12:00:00Z" }));
    }
    if (path === "/api/jobs/7/interview") return reply(interview);
    if (path.startsWith("/api/contacts")) return reply(contacts);
    if (path === "/api/pending") return reply({ applications: 0, messages: 0 });
    if (path === "/api/answers") return reply({ topics: [], specific: [] });
    if (path === "/api/profile") return reply({ detail: "sem perfil" }, 404);
    return reply({ id: 1, running: false, counters: {}, errors: [], can_start: true, can_stop: true, awaiting_score: 0 });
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

test("prepara só quando você pede e separa o que você tem do que falta", async () => {
  const user = start("#/entrevista/7");
  await user.click(await screen.findByRole("button", { name: "Preparar entrevista" }));
  await screen.findByRole("heading", { name: "O que você tem para mostrar" });
  expect(posts.map((p) => p.path)).toEqual(["/api/jobs/7/interview"]);
  screen.getByRole("heading", { name: "Python" });
  expect(screen.queryByRole("heading", { name: "Kafka" })).toBeNull();
  screen.getByText("Tópicos e partições.");
  screen.getByRole("button", { name: "Preparar de novo" });
  expect(screen.getByRole("link", { name: "Candidaturas" }).getAttribute("aria-current")).toBe("page");
});

test("se a IA falha, mostra o motivo e deixa tentar de novo", async () => {
  fail = true;
  const user = start("#/entrevista/7");
  await user.click(await screen.findByRole("button", { name: "Preparar entrevista" }));
  await screen.findByText(/limite do plano/);
  screen.getByRole("button", { name: "Preparar entrevista" });
});

test("mostra quem você conhece na empresa", async () => {
  start("#/entrevista/7");
  expect((await screen.findByRole("link", { name: "Bia Lima" })).getAttribute("href")).toContain("linkedin.com/in/bia");
  screen.getByText("Tech lead, Fintech X SA");
});

test("importa o arquivo de contatos, mesmo grande", async () => {
  contacts = { total: 0, items: [] };
  const user = start("#/perfil");
  const csv = "First Name,Last Name\n" + "x".repeat(70_000);
  await user.upload(await screen.findByLabelText("Arquivo Connections.csv"), new File([csv], "Connections.csv", { type: "text/csv" }));
  await screen.findByText("2 contatos importados");
  await waitFor(() => expect(posts).toHaveLength(1));
  expect(posts[0]).toEqual({ path: "/api/contacts", body: { csv }, keepalive: false });
});
