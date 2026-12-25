// Leva os rótulos da página ao night-shift (no seu PC) e traz as respostas de volta.
const PANEL = "http://127.0.0.1:8765";

async function api(path, body) {
  let res;
  try {
    res = await fetch(`${PANEL}/api/extension/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Night-Shift": "1" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("O night-shift está fechado. Abra o painel e tente de novo.");
  }
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    throw new Error(typeof detail === "string" ? detail : `Erro ${res.status} no night-shift.`);
  }
  return res.json();
}

async function inject(tabId) {
  // Formulário embutido em outro site vem num iframe: entra em todos os que a permissão deixa.
  const frames = await chrome.scripting.executeScript({
    target: { tabId, allFrames: true },
    files: ["page.js"],
  });
  return frames.map((f) => f.frameId);
}

async function call(tabId, frameId, method, ...args) {
  const [r] = await chrome.scripting.executeScript({
    target: { tabId, frameIds: [frameId] },
    func: (m, a) => globalThis.nightShift[m](...a),
    args: [method, args],
  });
  return r?.result;
}

async function readAll(tabId) {
  const out = [];
  for (const frameId of await inject(tabId)) {
    for (const f of (await call(tabId, frameId, "read")) ?? []) {
      out.push({ ...f, frameId, ref: `${frameId}:${f.id}` });
    }
  }
  return out;
}

const question = (f) => ({
  ref: f.ref, kind: f.kind, label: f.label.slice(0, 1000), hint: f.hint.slice(0, 1000), options: f.options,
});

const storageKey = (tabId) => `tab:${tabId}`;
const saved = async (tabId) => (await chrome.storage.session.get(storageKey(tabId)))[storageKey(tabId)] ?? {};
const save = async (tabId, patch) =>
  chrome.storage.session.set({ [storageKey(tabId)]: { ...(await saved(tabId)), ...patch } });
chrome.tabs.onRemoved.addListener((id) => chrome.storage.session.remove(storageKey(id)));

/** De que vaga é esta aba. Lembra pela aba: na Gupy o endereço muda ao clicar em candidatar. */
async function job(tabId) {
  const state = await saved(tabId);
  const tab = await chrome.tabs.get(tabId);
  let text = "";
  try {
    const parts = await chrome.scripting.executeScript({
      target: { tabId, allFrames: true },
      func: () => document.body?.innerText.slice(0, 5000) ?? "",
    });
    text = parts.map((p) => p.result ?? "").join("\n").slice(0, 20000);
  } catch {
    throw new Error("Esta página não pode ser lida. Abra o formulário da vaga.");
  }
  const found = await api("job", { url: tab.url ?? "", job_id: state.jobId ?? null, text });
  if (found.job) await save(tabId, { jobId: found.job.id });
  return { ...found, report: state.report ?? null };
}

async function fill(tabId) {
  const { jobId = null } = await saved(tabId);
  const fields = await readAll(tabId);
  if (!fields.length) throw new Error("Não achei formulário aqui. Abra a parte de candidatura da vaga.");
  const empty = fields.filter((f) => !f.value);
  const first = await api("resolve", { job_id: jobId, fields: empty.map(question) });
  const answers = new Map(first.answers.map((a) => [a.ref, a]));

  // Lista em React só mostra as opções depois de aberta: abre as que têm resposta e pergunta
  // de novo, agora com as opções.
  const combos = empty.filter((f) => f.kind === "combo" && answers.get(f.ref)?.value);
  const search = new Map(combos.map((f) => [f.ref, answers.get(f.ref).value.split(",")[0]]));
  for (const f of combos) {
    f.options = (await call(tabId, f.frameId, "comboOptions", f.id, search.get(f.ref))) ?? [];
  }
  if (combos.length) {
    const second = await api("resolve", { job_id: jobId, fields: combos.map(question) });
    for (const a of second.answers) answers.set(a.ref, a);
  }

  let cv = null;
  const filled = [];
  for (const f of empty) {
    const a = answers.get(f.ref);
    if (f.kind === "file") {
      if (!a?.resume) continue;
      cv ??= await api("cv", { job_id: jobId });
      if (await call(tabId, f.frameId, "write", f.id, "file", "", cv)) filled.push(f.ref);
    } else if (a?.value) {
      if (await call(tabId, f.frameId, "write", f.id, f.kind, a.value, search.get(f.ref) ?? null)) {
        filled.push(f.ref);
      }
    }
  }

  const after = await readAll(tabId);
  const personal = new Set(first.answers.filter((a) => a.sensitive).map((a) => a.ref));
  const left = after.filter((f) => !f.value);
  const report = {
    filled: filled.length,
    kept: fields.length - empty.length,
    cv: cv?.name ?? null,
    missing: left.filter((f) => f.required && !personal.has(f.ref) && f.kind !== "consent").map((f) => f.label),
    personal: left.filter((f) => personal.has(f.ref) || f.kind === "consent").map((f) => f.label),
    // O que ficou para você e dá para guardar depois que responder.
    learn: left.filter((f) => !personal.has(f.ref) && !["consent", "file"].includes(f.kind)).map((f) => f.ref),
  };
  await save(tabId, { report });
  return report;
}

/** Perguntas que ficaram para você e agora têm resposta. */
async function learnable(tabId) {
  const { report } = await saved(tabId);
  if (!report?.learn.length) return [];
  const refs = new Set(report.learn);
  return (await readAll(tabId))
    .filter((f) => refs.has(f.ref) && f.value && f.value.length <= 2000)
    .map((f) => ({ ref: f.ref, label: f.label.slice(0, 1000), value: f.value }));
}

async function learn(tabId, chosen) {
  const { jobId = null } = await saved(tabId);
  const answers = (await learnable(tabId))
    .filter((f) => chosen.includes(f.ref))
    .map(({ label, value }) => ({ label, value }));
  const result = await api("learn", { job_id: jobId, answers });
  const state = await saved(tabId);
  await save(tabId, { report: { ...state.report, learn: [] } });
  return result;
}

async function sent(tabId) {
  const { jobId } = await saved(tabId);
  if (!jobId) throw new Error("Esta vaga não está no night-shift.");
  return api("sent", { job_id: jobId });
}

const actions = { job, fill, learnable, learn, sent };

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  // Só o próprio popup manda; páginas não alcançam este canal.
  if (sender.id !== chrome.runtime.id || !Object.hasOwn(actions, msg.action)) return false;
  actions[msg.action](msg.tabId, msg.arg).then(
    (data) => reply({ data }),
    (e) => reply({ error: e.message }),
  );
  return true;
});
