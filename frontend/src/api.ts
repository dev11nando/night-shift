// Espelha os modelos de src/night_shift/web/api.py.
export type View = "fila" | "conferir" | "adiadas" | "aplicadas" | "descartadas" | "fechadas";
export type Action = "applied" | "discard" | "snooze" | "undo";

export interface JobRow {
  id: number;
  title: string;
  company: string;
  source: string;
  stack: string | null;
  level: string | null;
  work_model: string | null;
  contract: string | null;
  location: string | null;
  salary_min: number | null;
  salary_max: number | null;
  score: number | null;
  alerts: number;
  status: string;
  snoozed_until: string | null;
  closed: boolean;
}

export interface JobDetail extends JobRow {
  company_id: number | null;
  url: string;
  rationale: string | null;
  red_flags: string[];
  description: string;
  letter: string | null;
  letter_subject: string | null;
  /** Como foi o preenchimento feito por `night-shift apply`. */
  apply: {
    sent: boolean;
    filled: number;
    resume_attached: boolean;
    unanswered: number;
    captcha: string | null;
    shots: ("preenchido" | "confirmado")[];
  } | null;
  cv_name: string | null;
  has_form: boolean;
  applied_at: string | null;
}

export type Counts = Record<View | "awaiting_score", number>;

export interface DeskData {
  jobs: JobRow[];
  counts: Counts;
}

export interface FormRow {
  label: string;
  required: boolean;
  kind: "ok" | "missing" | "sensitive" | "file";
  value: string | null;
  options: string[] | null;
  key: string;
  topic: string | null;
}

export interface RunState {
  id: number | null;
  running: boolean;
  stage: string | null;
  item: string | null;
  status: string | null;
  counters: Record<string, number>;
  errors: string[];
  finished_at: string | null;
  can_start: boolean;
  can_stop: boolean;
  awaiting_score: number;
}

export interface Answers {
  topics: {
    key: string;
    label: string;
    help: string;
    options: { value: string; label: string }[] | null;
    value: string;
    known: string;
  }[];
  specific: { key: string; label: string; value: string }[];
}

export interface SalaryTarget {
  clt_min: number;
  pj_min: number | null;
}

export interface Preferences {
  levels: string[];
  work_models: string[];
  contracts: string[];
  locations: string[];
  salary: Record<string, SalaryTarget>;
  title_keywords: string[];
  keywords: string[];
  blocked_keywords: string[];
  stack_levels: Record<string, string[]>;
  gupy_search_terms: string[];
}

export interface Profile {
  name: string;
  preferences: Preferences;
  cvs: { stack: string; lang: string; name: string | null; editable: boolean }[];
}

export interface Engine {
  running: boolean;
  item: string | null;
  stages: { label: string; state: "done" | "active" | "todo" }[];
  elapsed: string | null;
  remaining: string | null;
  log: string[];
  recent: JobRow[];
  history: {
    id: number;
    started_at: string;
    finished_at: string | null;
    status: string;
    counters: Record<string, number>;
    errors: string[];
  }[];
}

export type MessageView = "prontas" | "sem-email" | "enviadas" | "descartadas";
export type MessageAction = "sent" | "discard" | "replied" | "undo";

export interface MessageText {
  to: string;
  subject: string;
  body: string;
}

export interface Message {
  id: number;
  company_id: number;
  company: string;
  about: string | null;
  to: string | null;
  contact_source: string | null;
  linkedin_url: string;
  subject: string;
  body: string;
  status: string;
  created_at: string;
  sent_at: string | null;
  /** Tem rascunho no Gmail. */
  gmail_draft: boolean;
  gmail_thread: string | null;
  reply: { at: string; kind: "reply" | "auto" | "bounce"; sender: string; text: string } | null;
}

export interface MessagesData {
  items: Message[];
  counts: Record<MessageView, number>;
  cv_name: string | null;
}

export type Stage = "aplicadas" | "resposta" | "entrevista" | "proposta" | "recusadas";

export interface BoardCard {
  job_id: number;
  title: string;
  company: string;
  applied_at: string | null;
  since: string;
  closed: boolean;
  notes: number;
  next_action: string | null;
  next_action_on: string | null;
}

export interface BoardData {
  columns: { key: Stage; label: string; cards: BoardCard[] }[];
  steps: { label: string; reached: number; rate: number | null }[];
  sources: { source: string; reached: number[] }[];
  messages_sent: number;
  messages_replied: number;
}

export interface Tracking {
  job_id: number;
  title: string;
  company: string;
  company_id: number | null;
  url: string;
  closed: boolean;
  stage: Stage;
  applied_at: string | null;
  events: { at: string; status: string }[];
  notes: { id: number; at: string; text: string }[];
  next_action: string | null;
  next_action_on: string | null;
}

export interface CompanyRow {
  id: number;
  name: string;
  sector: string | null;
  open_jobs: number;
  applications: number;
  messages: number;
}

export interface CompanyDetail {
  id: number;
  name: string;
  sector: string | null;
  about: string | null;
  website: string | null;
  careers_url: string | null;
  contact: string | null;
  contact_source: string | null;
  linkedin_url: string;
  jobs: JobRow[];
  messages: {
    id: number;
    subject: string;
    status: string;
    to: string | null;
    created_at: string;
    sent_at: string | null;
  }[];
}

export interface GmailStatus {
  configured: boolean;
  connected: boolean;
  email: string | null;
  error: string | null;
}

interface Evidenced {
  /** Frases do seu CV; vazio quando a vaga pede e você não tem. */
  evidence: string[];
}

export interface InterviewData {
  title: string;
  company: string;
  url: string;
  prep: {
    focus: string;
    topics: (Evidenced & { name: string; review: string })[];
    questions: (Evidenced & { question: string; tip: string })[];
    ask: string[];
  } | null;
  created_at: string | null;
  working: boolean;
  can_write: boolean;
}

export interface ContactsData {
  total: number;
  items: {
    id: number;
    name: string;
    company: string;
    position: string | null;
    url: string | null;
    connected_on: string | null;
  }[];
}

export interface Pending {
  applications: number;
  messages: number;
}

export interface SalaryJob {
  id: number;
  title: string;
  company: string;
  url: string;
  level: string | null;
  contract: string | null;
  salary_min: number | null;
  salary_max: number | null;
}

export interface MarketData {
  buckets: {
    level: string | null;
    contract: string | null;
    count: number;
    median_min: number | null;
    median_max: number | null;
  }[];
  jobs: SalaryJob[];
}

export interface Bullet {
  id: string;
  text: string;
  tags: string[];
}

export interface Cv {
  headline: string;
  contact: { phone: string | null; location: string | null; linkedin: string | null; github: string | null };
  summary: string;
  experiences: { company: string; role: string; period: string; bullets: Bullet[] }[];
  projects: { name: string; context: string | null; period: string | null; bullets: Bullet[] }[];
  education: { school: string; course: string; period: string | null }[];
  courses: string[];
  skills: string[];
  languages: { name: string; level: string }[];
}

export interface CvDoc {
  cv: Cv;
  version: string;
  name: string;
  email: string;
  has_other: boolean;
  gaps: string[];
}

export interface CvPreview {
  image: string;
  pages: number;
  scale: number;
  dropped_courses: boolean;
  trimmed_bullets: number;
}

export interface Filters {
  view: View;
  q: string;
  stack: string;
  order: string;
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const payload = body === undefined ? undefined : JSON.stringify(body);
  const init: RequestInit =
    body === undefined
      ? {}
      : {
          method: "POST",
          // Termina de gravar mesmo se você trocar de página logo depois da tecla.
          // O navegador recusa keepalive em corpo acima de 64 KB (o arquivo de contatos).
          keepalive: payload!.length < 20_000,
          headers: { "Content-Type": "application/json", "X-Night-Shift": "1" },
          body: payload,
        };
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new Error("O painel não respondeu. Ele ainda está aberto no terminal?");
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : `erro ${res.status} no painel`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  desk: (f: Filters) => call<DeskData>(`/desk?${new URLSearchParams({ ...f })}`),
  job: (id: number) => call<JobDetail>(`/jobs/${id}`),
  form: (id: number) => call<FormRow[]>(`/jobs/${id}/form`),
  decide: (id: number, action: Action, until?: string) =>
    call<Counts>(`/jobs/${id}/decision`, { action, until: until ?? null }),
  answer: (row: Pick<FormRow, "key" | "label"> & { topic?: string | null }, value: string) =>
    call<{ message: string }>("/answers", {
      key: row.key,
      label: row.label,
      topic: row.topic ?? "",
      value,
    }),
  answers: () => call<Answers>("/answers"),
  profile: () => call<Profile>("/profile"),
  savePreferences: (p: Preferences) =>
    call<{ preferences: Preferences; back: number; cut: number }>("/profile/preferences", p),
  cv: (stack: string, lang: string) => call<CvDoc>(`/cv/${stack}/${lang}`),
  previewCv: (stack: string, lang: string, cv: Cv) => call<CvPreview>(`/cv/${stack}/${lang}/preview`, cv),
  saveCv: (stack: string, lang: string, cv: Cv, version: string) =>
    call<CvDoc>(`/cv/${stack}/${lang}`, { cv, version }),
  messages: (view: MessageView) => call<MessagesData>(`/messages?view=${view}`),
  editMessage: (id: number, m: MessageText) => call<Message>(`/messages/${id}`, m),
  decideMessage: (id: number, action: MessageAction) => call<Message>(`/messages/${id}/decision`, { action }),
  gmail: () => call<GmailStatus>("/gmail"),
  gmailClient: (content: string) => call<GmailStatus>("/gmail/client", { content }),
  connectGmail: () => call<{ url: string }>("/gmail/connect", {}),
  disconnectGmail: () => call<GmailStatus>("/gmail/disconnect", {}),
  checkGmail: (force = false) =>
    call<{ replies: number; sent: number; bounced: number }>(`/gmail/check?force=${force}`, {}),
  draftMessage: (id: number) => call<Message>(`/messages/${id}/draft`, {}),
  /** Envia de verdade. O servidor recusa se o texto não for o que está salvo. */
  sendMessage: (id: number, m: MessageText) => call<Message>(`/messages/${id}/send`, m),
  interview: (jobId: number) => call<InterviewData>(`/jobs/${jobId}/interview`),
  writeInterview: (jobId: number) => call<InterviewData>(`/jobs/${jobId}/interview`, {}),
  contacts: (company: string) => call<ContactsData>(`/contacts?${new URLSearchParams({ company })}`),
  importContacts: (csv: string) => call<{ total: number }>("/contacts", { csv }),
  clearContacts: () => call<{ total: number }>("/contacts/clear", {}),
  pending: () => call<Pending>("/pending"),
  market: () => call<MarketData>("/market"),
  system: () => call<{ schedule: string | null; can_turn_off: boolean }>("/system"),
  turnOff: () => call<{ report: string[] }>("/system/off", {}),
  engine: () => call<Engine>("/engine"),
  board: () => call<BoardData>("/board"),
  tracking: (id: number) => call<Tracking>(`/jobs/${id}/tracking`),
  move: (id: number, to: Stage) => call<Tracking>(`/jobs/${id}/stage`, { to }),
  undoMove: (id: number, to: Stage) => call<Tracking>(`/jobs/${id}/stage/undo`, { to }),
  addNote: (id: number, text: string) => call<Tracking>(`/jobs/${id}/notes`, { text }),
  deleteNote: (id: number, note: number) =>
    call<Tracking>(`/jobs/${id}/notes/${note}/delete`, {}),
  setNext: (id: number, text: string, on: string | null) =>
    call<Tracking>(`/jobs/${id}/next`, { text, on }),
  companies: (q: string) => call<CompanyRow[]>(`/companies?${new URLSearchParams({ q })}`),
  company: (id: number) => call<CompanyDetail>(`/companies/${id}`),
  run: () => call<RunState>("/run"),
  startRun: () => call<{ message: string }>("/run/start", {}),
  stopRun: () => call<{ message: string }>("/run/stop", {}),
};
