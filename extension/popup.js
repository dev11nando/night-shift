const $ = (id) => document.getElementById(id);
const param = new URLSearchParams(location.search).get("tab");
const tabId = param ? Number(param) : (await chrome.tabs.query({ active: true, currentWindow: true }))[0].id;

async function send(action, arg) {
  const r = await chrome.runtime.sendMessage({ action, tabId, arg });
  if (r.error) throw new Error(r.error);
  return r.data;
}

// Rótulos vêm da página: sempre como texto, nunca como HTML.
function el(tag, text, cls) {
  const e = document.createElement(tag);
  e.textContent = text;
  if (cls) e.className = cls;
  return e;
}

function fail(e) {
  $("error").textContent = e.message;
  $("error").hidden = false;
}

function showJob({ job, sent, looks_sent }) {
  $("job").replaceChildren(
    ...(job
      ? [el("h1", job.title), el("p", job.company, "muted")]
      : [el("h1", "Vaga fora do night-shift"), el("p", "Dá para preencher mesmo assim, com o CV de Python.", "muted")]),
  );
  $("sent").hidden = !job || sent;
  if (sent) $("job").append(el("p", "Marcada como enviada", "muted"));
  else if (looks_sent && job) {
    $("job").append(el("p", "Parece que a candidatura foi enviada. Confirme abaixo.", "warn"));
    $("sent").className = "primary";
    $("fill").className = "";
  }
}

function list(title, items, cls) {
  if (!items.length) return [];
  const ul = document.createElement("ul");
  for (const i of items) ul.append(el("li", i));
  return [el("h2", title, cls), ul];
}

function showReport(r) {
  if (!r) return;
  const n = r.filled === 1 ? "1 campo preenchido" : `${r.filled} campos preenchidos`;
  $("report").replaceChildren(
    el("p", r.cv ? `${n}, com ${r.cv}` : n),
    ...list("Obrigatórias sem resposta", r.missing, "warn"),
    ...list("Só você responde", r.personal),
    el("p", "Confira tudo antes de enviar.", "muted"),
  );
}

async function showLearn() {
  const items = await send("learnable");
  $("learn").hidden = !items.length;
  $("learn").querySelector("ul").replaceChildren(
    ...items.map((i) => {
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = i.ref;
      // Texto longo costuma falar da empresa: só guarda se você marcar.
      box.checked = i.value.length <= 80;
      const label = document.createElement("label");
      label.append(box, ` ${i.label}: ${i.value}`);
      const li = document.createElement("li");
      li.append(label);
      return li;
    }),
  );
}

function on(button, work) {
  button.addEventListener("click", async () => {
    $("error").hidden = true;
    button.disabled = true;
    try {
      await work();
    } catch (e) {
      fail(e);
    }
    button.disabled = false;
  });
}

on($("fill"), async () => {
  $("report").replaceChildren(el("p", "Preenchendo…", "muted"));
  try {
    showReport(await send("fill"));
  } catch (e) {
    $("report").replaceChildren();
    throw e;
  }
});
on($("sent"), async () => {
  await send("sent");
  showJob(await send("job"));
});
on($("learn").querySelector("button"), async () => {
  const chosen = [...$("learn").querySelectorAll("input:checked")].map((i) => i.value);
  if (!chosen.length) throw new Error("Marque o que quer guardar.");
  const r = await send("learn", chosen);
  $("learn").hidden = true;
  $("report").replaceChildren(el("p", r.message));
});

try {
  const found = await send("job");
  showJob(found);
  $("actions").hidden = false;
  showReport(found.report);
  await showLearn();
} catch (e) {
  $("job").replaceChildren(el("h1", "night-shift"));
  fail(e);
}
document.body.dataset.ready = "1";
