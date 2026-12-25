// Roda dentro da página, só quando você pede. Lê rótulos e escreve valores; quem decide a
// resposta é o night-shift (domain/form_fields.py). Nunca clica em enviar.
globalThis.nightShift ??= (() => {
  const TEXT = new Set(["text", "email", "tel", "url", "number", "textarea"]);
  const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
  const visible = (el) => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const byIds = (ids) =>
    (ids || "").split(/\s+/).map((id) => document.getElementById(id)?.innerText || "").join(" ");
  const labelOf = (el) =>
    clean(
      el.labels?.[0]?.innerText ||
        byIds(el.getAttribute("aria-labelledby")) ||
        el.getAttribute("aria-label") ||
        el.placeholder ||
        el.name ||
        el.id,
    );
  const isCombo = (el) => el.getAttribute("role") === "combobox";
  const comboValue = (el) =>
    clean(
      el.closest('[class*="select__control"]')?.querySelector('[class*="single-value"], [class*="multi-value"]')
        ?.innerText || el.value,
    );
  const starred = (label) => /[*✱]\s*$/.test(label);
  const required = (el, label) =>
    el.required || el.getAttribute("aria-required") === "true" || starred(label);

  const elements = new Map(); // id → elemento, ou lista de opções do grupo
  let nextId = 0;
  const ids = new WeakMap();
  const idOf = (key, value) => {
    if (!ids.has(key)) ids.set(key, String(nextId++));
    elements.set(ids.get(key), value);
    return ids.get(key);
  };

  /** Título do grupo de rádio/checkbox: <legend> ou o rótulo do role=radiogroup/group. */
  function groupOf(el) {
    const box = el.closest('fieldset, [role="radiogroup"], [role="group"]');
    if (!box) return null;
    const title = clean(
      box.querySelector("legend")?.innerText ||
        byIds(box.getAttribute("aria-labelledby")) ||
        box.getAttribute("aria-label"),
    );
    return title ? { box, title } : null;
  }

  function read() {
    elements.clear();
    const out = [];
    const groups = new Map();
    for (const el of document.querySelectorAll("input, textarea, select")) {
      if (el.disabled || el.readOnly || el.getAttribute("aria-hidden") === "true") continue;
      const type = el.tagName === "INPUT" ? el.type : el.tagName.toLowerCase();
      if (type === "file") {
        const label = labelOf(el);
        out.push({
          id: idOf(el, el), kind: "file", label, hint: clean(`${label} ${el.name} ${el.id}`),
          required: required(el, label), value: el.files.length ? el.files[0].name : "", options: null,
        });
        continue;
      }
      if (type === "radio" || type === "checkbox") {
        const group = groupOf(el);
        if (!visible(el) && !visible(el.labels?.[0] ?? el)) continue;
        const key = group?.box ?? el;
        if (!groups.has(key)) {
          const label = group?.title ?? labelOf(el);
          const row = { kind: "choice", label, hint: "", required: false, value: "", options: [], inputs: [] };
          groups.set(key, row);
          out.push(row);
        }
        const row = groups.get(key);
        const text = clean(el.labels?.[0]?.innerText || el.getAttribute("aria-label") || el.value);
        row.required ||= required(el, row.label);
        row.options.push(text);
        row.inputs.push(el);
        if (el.checked) row.value = clean(`${row.value} ${text}`);
        continue;
      }
      if (!visible(el)) continue;
      const label = labelOf(el);
      const base = { id: idOf(el, el), label, hint: "", required: required(el, label) };
      if (type === "select") {
        const options = [...el.options].map((o) => clean(o.text));
        const value = el.selectedIndex > 0 ? options[el.selectedIndex] : "";
        out.push({ ...base, kind: "select", value, options });
      } else if (isCombo(el)) {
        out.push({ ...base, kind: "combo", value: comboValue(el), options: null });
      } else if (TEXT.has(type)) {
        out.push({ ...base, kind: "text", value: el.value.trim(), options: null });
      }
    }
    for (const [key, row] of groups) {
      row.id = idOf(key, row.inputs);
      delete row.inputs;
      // Caixa solta ("Li e concordo") é aceite: não é lista de escolha, fica para você.
      if (row.options.length < 2) row.kind = "consent";
    }
    return out;
  }

  const fire = (el, ...types) => {
    for (const t of types) el.dispatchEvent(new Event(t, { bubbles: true }));
  };

  function setText(el, value) {
    el.focus();
    el.value = value;
    fire(el, "input", "change");
    el.blur();
    return el.value !== "";
  }

  // ---- lista em React (react-select): abre, lê e clica como uma pessoa faria.
  const mouse = (el, type) =>
    el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, button: 0, view: window }));
  const key = (el, k) => el.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true }));

  async function openCombo(el, search) {
    el.focus();
    const items = () => {
      const box = document.getElementById(el.getAttribute("aria-controls") || el.getAttribute("aria-owns") || "");
      return box ? [...box.querySelectorAll('[role="option"]')] : [];
    };
    const wait = async (ms) => {
      for (let t = 0; t < ms && !items().length; t += 50) await sleep(50);
      return items();
    };
    const open = () => el.getAttribute("aria-expanded") === "true";
    if (!open()) {
      // A lista do Greenhouse só abre com o clique completo.
      const control = el.closest('[class*="select__control"]') ?? el;
      for (const t of ["mousedown", "mouseup", "click"]) mouse(control, t);
      for (let t = 0; t < 300 && !open(); t += 50) await sleep(50);
      if (!open()) key(el, "ArrowDown");
    }
    let found = await wait(800);
    if (!found.length && search) {
      // Lista que só busca depois de digitar (cidade, escola).
      el.value = search;
      fire(el, "input");
      found = await wait(3000);
    }
    return found;
  }
  function closeCombo(el) {
    key(el, "Escape");
    el.blur();
  }

  async function comboOptions(id, search) {
    const el = elements.get(id);
    if (!el?.isConnected) return [];
    const options = (await openCombo(el, search)).map((o) => clean(o.innerText));
    closeCombo(el);
    return options;
  }

  async function pickCombo(el, value, search) {
    const item = (await openCombo(el, search)).find((o) => clean(o.innerText) === value);
    if (item) {
      for (const t of ["mousedown", "mouseup", "click"]) mouse(item, t);
      await sleep(50);
    }
    closeCombo(el);
    return !!item && comboValue(el) !== "";
  }

  function attach(el, file) {
    const bytes = Uint8Array.from(atob(file.base64), (c) => c.charCodeAt(0));
    const data = new DataTransfer();
    data.items.add(new File([bytes], file.name, { type: "application/pdf" }));
    el.files = data.files;
    fire(el, "input", "change");
    return true;
  }

  /** Escreve uma resposta. Nunca troca o que você já preencheu. */
  async function write(id, kind, value, extra) {
    const el = elements.get(id);
    try {
      if (Array.isArray(el)) {
        const input = el.find((i) => clean(i.labels?.[0]?.innerText || i.getAttribute("aria-label") || i.value) === value);
        if (!input || el.some((i) => i.checked)) return false;
        input.click();
        return input.checked;
      }
      if (!el?.isConnected) return false;
      if (kind === "file") return el.files.length ? false : attach(el, extra);
      if (kind === "select") {
        const i = [...el.options].findIndex((o) => clean(o.text) === value);
        if (i < 0 || el.selectedIndex > 0) return false;
        el.selectedIndex = i;
        fire(el, "input", "change");
        return true;
      }
      if (kind === "combo") return comboValue(el) ? false : await pickCombo(el, value, extra);
      return el.value.trim() ? false : setText(el, value);
    } catch {
      return false; // campo diferente do esperado: fica para você
    }
  }

  return { read, write, comboOptions };
})();
