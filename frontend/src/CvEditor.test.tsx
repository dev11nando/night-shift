import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

const cv = {
  headline: "Backend", contact: { phone: "11", location: null, linkedin: null, github: null }, summary: "Resumo",
  experiences: [{
    company: "Acme", role: "Dev", period: "2024-02/2026-08",
    bullets: [{ id: "a", text: "Primeiro", tags: ["x"] }, { id: "b", text: "Segundo", tags: [] }],
  }],
  projects: [], education: [], courses: ["Curso 1"], skills: ["Python", "AWS"], languages: [],
};
let posts: { path: string; body: any }[];
let version: number;

beforeEach(() => {
  location.hash = "#/perfil/cv/ia-pt";
  posts = [];
  version = 1;
  let saved: unknown = cv;
  const doc = () => ({ cv: saved, version: `v${version}`, name: "Ana", email: "a@b", has_other: true, gaps: ["Habilidades: 2 em português, 3 em inglês"] });
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const reply = (data: unknown) => new Response(JSON.stringify(data));
    if (path.endsWith("/preview"))
      return reply({ image: "AAAA", pages: 1, scale: 0.92, dropped_courses: false, trimmed_bullets: 0 });
    if (init?.method === "POST") {
      const body = JSON.parse(init.body as string);
      posts.push({ path, body });
      saved = body.cv;
      version++;
      return reply(doc());
    }
    if (path === "/api/cv/ia/pt") return reply(doc());
    if (path === "/api/profile" || path === "/api/answers") return new Response("{}", { status: 500 });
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
const saveButton = () => screen.findByRole<HTMLButtonElement>("button", { name: "Salvar CV" });

test("edita, reordena, salva e desfaz", async () => {
  const user = start();
  expect((await saveButton()).disabled).toBe(true);
  await screen.findByText("Cabe em uma página, com a letra em 92%.");
  screen.getByText("Habilidades: 2 em português, 3 em inglês");

  await user.click(screen.getByRole("button", { name: "Descer item 1" }));
  await user.click(screen.getByRole("button", { name: "Novo item" }));
  await user.type(screen.getByLabelText("Acme, item 3"), "Terceiro");
  await user.type(screen.getByLabelText(/^Habilidades/), ", Docker,");
  await user.click(await saveButton());

  await screen.findByText("CV salvo e PDF atualizado");
  expect(posts[0]).toMatchObject({ path: "/api/cv/ia/pt", body: { version: "v1", cv: { skills: ["Python", "AWS", "Docker"] } } });
  const bullets = posts[0]!.body.cv.experiences[0].bullets;
  expect(bullets.map((b: any) => b.text)).toEqual(["Segundo", "Primeiro", "Terceiro"]);
  expect(bullets[1].tags).toEqual(["x"]);
  expect(bullets[2].id).toMatch(/^new:/);
  await waitFor(async () => expect((await saveButton()).disabled).toBe(true));

  await user.click(screen.getByRole("button", { name: /Desfazer/ }));
  await screen.findByText("CV de volta à versão anterior");
  expect(posts[1]!.body).toEqual({ version: "v2", cv });
});

test("trocar de tela não perde o que você escreveu; descartar volta ao salvo", async () => {
  const user = start();
  await user.type(await screen.findByLabelText("Título"), " Python{Enter}");
  expect(posts).toEqual([]); // Enter não salva
  location.hash = "#/perfil";
  await waitFor(() => expect(screen.queryByLabelText("Título")).toBeNull());
  location.hash = "#/perfil/cv/ia-pt";
  expect((await screen.findByLabelText<HTMLInputElement>("Título")).value).toBe("Backend Python");
  await user.click(screen.getByRole("button", { name: "Descartar mudanças" }));
  await waitFor(() => expect(screen.getByLabelText<HTMLInputElement>("Título").value).toBe("Backend"));
});
