"""Preenche um formulário de candidatura aberto no Playwright. Nunca clica em enviar.

Funciona por rótulo (não por seletor fixo de cada ATS), então serve para Greenhouse, Lever
e Ashby e resiste a mudanças pequenas de layout. Em listas, só escolhe quando uma opção
corresponde com certeza à sua resposta (``domain/answers.py``).
"""

from dataclasses import dataclass, field

from playwright.sync_api import Locator, Page

from night_shift.domain.candidate import Candidate
from night_shift.domain.form_fields import Field, classify

CAPTCHA_FRAMES = ("recaptcha", "hcaptcha", "challenges.cloudflare.com", "turnstile")


@dataclass
class FillReport:
    filled: list[str] = field(default_factory=list)
    sensitive_skipped: list[str] = field(default_factory=list)
    unanswered_required: list[str] = field(default_factory=list)
    resume_attached: bool = False
    captcha: str | None = None

    def as_dict(self) -> dict:
        return {
            "filled": self.filled,
            "sensitive_skipped": self.sensitive_skipped,
            "unanswered_required": self.unanswered_required,
            "resume_attached": self.resume_attached,
            "captcha": self.captcha,
        }


# Lê rótulo, tipo e obrigatoriedade de cada campo visível de uma vez só.
_FIELDS_JS = """() => {
  const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const labelOf = el => {
    if (el.labels && el.labels.length) return el.labels[0].innerText;
    const by = el.getAttribute('aria-labelledby');
    if (by) return by.split(' ').map(id => document.getElementById(id)?.innerText || '').join(' ');
    return el.getAttribute('aria-label') || el.placeholder || '';
  };
  return [...document.querySelectorAll('input, textarea, select')].map((el, i) => {
    el.setAttribute('data-ns-idx', i);
    return {
      idx: i,
      tag: el.tagName.toLowerCase(),
      type: (el.type || '').toLowerCase(),
      name: el.name || '',
      id: el.id || '',
      combo: el.getAttribute('role') === 'combobox',
      ghost: el.getAttribute('aria-hidden') === 'true',
      label: (labelOf(el) || '').replace(/\\s+/g, ' ').trim(),
      required: el.required || el.getAttribute('aria-required') === 'true',
      visible: visible(el) || el.type === 'file',
      empty: el.type === 'checkbox' || el.type === 'radio' ? null : !el.value,
    };
  });
}"""

# Obrigatório = atributo required/aria-required OU rótulo terminado em * / ✱: muitos
# formulários em React (ex.: Greenhouse do BTG) só marcam com o asterisco visual.
_UNANSWERED_JS = """() => {
  const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const labelOf = el => {
    if (el.labels && el.labels.length) return el.labels[0].innerText;
    const by = el.getAttribute('aria-labelledby');
    if (by) return by.split(' ').map(id => document.getElementById(id)?.innerText || '').join(' ');
    return el.getAttribute('aria-label') || el.placeholder || el.name || el.id || '';
  };
  const groupLabel = el => el.closest('fieldset')?.querySelector('legend')?.innerText || '';
  const chosen = el => el.value
    || el.closest('[class*="select__control"]')?.querySelector('[class*="single-value"]');
  const out = [];
  const seenRadio = new Set();
  for (const el of document.querySelectorAll('input, textarea, select')) {
    if (el.type === 'hidden' || (el.type !== 'file' && !visible(el))) continue;
    if (el.getAttribute('aria-hidden') === 'true') continue;  // campo de apoio do react-select
    const group = el.type === 'radio' || el.type === 'checkbox' ? groupLabel(el) : '';
    const label = (group || labelOf(el) || '').replace(/\\s+/g, ' ').trim();
    const req = el.required || el.getAttribute('aria-required') === 'true'
      || /[*✱]\\s*$/.test(label);
    if (!req) continue;
    if (el.type === 'radio') {
      if (seenRadio.has(el.name)) continue;
      seenRadio.add(el.name);
      if (!document.querySelector(`input[name="${CSS.escape(el.name)}"]:checked`)) out.push(label);
    } else if (el.type === 'checkbox') {
      if (group && el.name) {
        if (seenRadio.has(el.name)) continue;
        seenRadio.add(el.name);
        if (document.querySelector(`input[name="${CSS.escape(el.name)}"]:checked`)) continue;
        out.push(label);
      } else if (!el.checked) out.push(label);
    } else if (el.getAttribute('role') === 'combobox') {
      if (!chosen(el)) out.push(label);
    } else if (el.type === 'file') {
      if (!el.files || !el.files.length) out.push(label);
    } else if (!el.value) {
      out.push(label);
    }
  }
  return out;
}"""


# Grupos de rádio/checkbox com título (<legend>): "Nível de inglês?" → Básico, Intermediário...
_GROUPS_JS = """() => {
  const groups = {};
  for (const el of document.querySelectorAll('fieldset input')) {
    if (el.type !== 'radio' && el.type !== 'checkbox') continue;
    const legend = el.closest('fieldset').querySelector('legend');
    if (!legend || !el.name) continue;
    const g = groups[el.name] ??= {
      label: legend.innerText.replace(/\\s+/g, ' ').trim(), options: [], done: false };
    const text = (el.labels?.[0]?.innerText || el.value || '').replace(/\\s+/g, ' ').trim();
    g.options.push({ idx: +el.getAttribute('data-ns-idx'), text });
    g.done ||= el.checked;
  }
  return Object.values(groups).filter(g => g.options.length > 1 && !g.done);
}"""


def detect_captcha(page: Page) -> str | None:
    for frame in page.frames:
        url = frame.url.lower()
        for marker in CAPTCHA_FRAMES:
            if marker in url:
                return marker
    return None


def _control(page: Page, idx: int) -> Locator:
    return page.locator(f'[data-ns-idx="{idx}"]')


def _pick_native(page: Page, idx: int, cand: Candidate, label: str, last: bool) -> bool:
    control = _control(page, idx)
    if control.evaluate("e => e.selectedIndex > 0"):
        return False  # já tem escolha
    options = [o.strip() for o in control.locator("option").all_inner_texts()]
    value = cand.resolve(label, options, has_last_name=last).value
    if value is None:
        return False
    control.select_option(index=options.index(value), timeout=3000)
    return True


def _pick_combo(page: Page, idx: int, cand: Candidate, label: str, last: bool) -> bool:
    """Lista em React (Greenhouse): abre, lê as opções e clica na que corresponde."""
    control = _control(page, idx)
    # Pula a abertura quando nem há resposta para esse assunto.
    answer = cand.resolve(label, None, has_last_name=last).value
    if answer is None:
        return False
    control.click(timeout=3000)
    try:
        listbox = control.get_attribute("aria-controls", timeout=2000)
        if not listbox:
            return False
        items = page.locator(f'[id="{listbox}"] [role="option"]')
        try:
            items.first.wait_for(state="visible", timeout=1500)
        except Exception:
            # Lista que só busca depois de digitar (cidade, escola).
            control.fill(answer.split(",")[0], timeout=2000)
            items.first.wait_for(state="visible", timeout=3000)
        options = [" ".join(o.split()) for o in items.all_inner_texts()]
        value = cand.resolve(label, options, has_last_name=last).value
        if value is None:
            return False
        items.nth(options.index(value)).click(timeout=3000)
        return True
    finally:
        page.keyboard.press("Escape")


def fill_form(page: Page, cand: Candidate) -> FillReport:
    report = FillReport()
    fields = page.evaluate(_FIELDS_JS)
    has_last_name = any(
        classify(f["label"], [], False).field is Field.LAST_NAME for f in fields if f["visible"]
    )
    resume_target = None

    for f in fields:
        if (
            not f["visible"]
            or f["ghost"]
            or f["type"] in ("hidden", "submit", "button", "checkbox", "radio")
        ):
            continue
        label = f["label"] or f["name"] or f["id"]
        resolved = cand.resolve(label, has_last_name=has_last_name)
        if resolved.sensitive:
            report.sensitive_skipped.append(label)
            continue

        if f["type"] == "file":
            hint = f"{label} {f['name']} {f['id']}"
            is_resume = classify(hint, [], False).field is Field.RESUME
            if is_resume and resume_target is None:
                resume_target = f["idx"]
            continue

        try:
            if f["tag"] == "select":
                done = _pick_native(page, f["idx"], cand, label, has_last_name)
            elif f["combo"]:
                done = _pick_combo(page, f["idx"], cand, label, has_last_name)
            elif resolved.value and f["empty"]:
                _control(page, f["idx"]).fill(resolved.value, timeout=3000)
                done = True
            else:
                done = False
        except Exception:
            continue  # campo diferente do esperado: fica para você
        if done:
            report.filled.append(label)

    for group in page.evaluate(_GROUPS_JS):
        options = [o["text"] for o in group["options"]]
        resolved = cand.resolve(group["label"], options)
        if resolved.sensitive:
            report.sensitive_skipped.append(group["label"])
        elif resolved.value is not None:
            idx = group["options"][options.index(resolved.value)]["idx"]
            try:
                _control(page, idx).check(timeout=3000)
            except Exception:
                continue
            report.filled.append(group["label"])

    # Formulário sem rótulo claro de currículo: usa o primeiro upload.
    if resume_target is None:
        uploads = [f for f in fields if f["type"] == "file"]
        resume_target = uploads[0]["idx"] if uploads else None
    if resume_target is not None and cand.resume_pdf.exists():
        try:
            _control(page, resume_target).set_input_files(str(cand.resume_pdf), timeout=5000)
            report.resume_attached = True
        except Exception:
            pass

    report.captcha = detect_captcha(page)
    report.unanswered_required = [
        label for label in page.evaluate(_UNANSWERED_JS) if label not in report.filled
    ]
    return report
