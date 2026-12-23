"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ArrowUp, BookOpenCheck, ShieldCheck, Sparkles } from "lucide-react";
import { apiFetch, type Citation, type Collection, type Page, streamQuery } from "@/lib/api";

// Public read-only demo: no session, no conversation persistence, stateless
// questions against the seeded synthetic handbook through /api/demo. Every
// mutation path is refused server-side by the demo proxy's allowlist.

type StreamState = "idle" | "retrieving" | "generating" | "streaming" | "complete" | "refused" | "error";
type DemoMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  state: StreamState;
};

const DEMO_BASE = "/api/demo";

export function DemoWorkspace({ locale }: { locale: string }) {
  const t = useTranslations("common");
  const [messages, setMessages] = useState<DemoMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [openCitation, setOpenCitation] = useState<string | null>(null);
  const queryBox = useRef<HTMLTextAreaElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const collections = useQuery({
    queryKey: ["demo-collections"],
    queryFn: () => apiFetch<Page<Collection>>("collections?limit=100", undefined, DEMO_BASE),
  });
  const selected = (collections.data?.items ?? []).slice(0, 3).map((item) => item.id);

  function onComposerKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void sendQuestion();
    }
  }

  async function sendQuestion() {
    const text = question.trim();
    if (!text || busy) return;
    if (selected.length === 0) {
      setError(t("allCollections"));
      return;
    }
    setQuestion("");
    setError("");
    setBusy(true);
    const userMessage: DemoMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      citations: [],
      state: "complete",
    };
    const assistant: DemoMessage = {
      id: crypto.randomUUID(),
      role: "assistant",
      content: "",
      citations: [],
      state: "retrieving",
    };
    setMessages((current) => [...current, userMessage, assistant]);
    try {
      await streamQuery(
        { question: text, collection_ids: selected, conversation_id: null, stream: true },
        new AbortController().signal,
        (name, data) => {
          if (name === "retrieval_started") {
            setMessages((current) => current.map((item) => (item.id === assistant.id ? { ...item, state: "retrieving" } : item)));
            return;
          }
          if (name === "generation_started") {
            setMessages((current) => current.map((item) => (item.id === assistant.id ? { ...item, state: "generating" } : item)));
            return;
          }
          if (name === "citations") {
            const items = Array.isArray(data.citations) ? (data.citations as Citation[]) : [];
            setMessages((current) => current.map((item) => (item.id === assistant.id ? { ...item, citations: items, state: "streaming" } : item)));
            return;
          }
          if (name === "token" && typeof data.text === "string") {
            setMessages((current) => current.map((item) => (item.id === assistant.id ? { ...item, content: item.content + data.text, state: "streaming" } : item)));
            return;
          }
          if (name === "refusal") {
            const textValue = typeof data.message === "string" ? data.message : t("insufficient");
            setMessages((current) => current.map((item) => (item.id === assistant.id ? { ...item, content: textValue, state: "refused" } : item)));
            return;
          }
          if (name === "done") {
            setMessages((current) =>
              current.map((item) =>
                item.id === assistant.id ? { ...item, state: item.state === "refused" ? "refused" : "complete" } : item,
              ),
            );
            return;
          }
          if (name === "error") {
            const problem = typeof data.problem === "object" && data.problem !== null ? (data.problem as Record<string, unknown>) : {};
            throw new Error(typeof problem.detail === "string" ? problem.detail : t("networkError"));
          }
        },
        DEMO_BASE,
      );
    } catch (err) {
      const status = (err as Error & { status?: number }).status;
      const message = status === 429 ? t("demoQuota") : err instanceof Error ? err.message : t("networkError");
      setError(message);
      setMessages((current) =>
        current.map((item) => (item.id === assistant.id && !item.content ? { ...item, content: message, state: "error" } : item)),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-[1600px] gap-5">
      <section className="surface flex min-h-[calc(100vh-148px)] min-w-0 flex-col overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4 sm:px-7">
          <div className="min-h-0">
            <div className="flex items-center gap-2">
              <span className="grid h-8 w-8 place-items-center rounded-xl bg-brand-tint text-brand">
                <Sparkles size={16} />
              </span>
              <h2 className="truncate text-sm font-semibold">{t("demoBadge")}</h2>
              <span className="rounded-full border border-line bg-panel-soft px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted">
                {locale === "sw" ? "Soma tu" : "Read only"}
              </span>
            </div>
            <p className="mt-1 pl-10 text-xs text-muted">{t("demoNote")}</p>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-panel px-3 py-1.5 text-[11px] font-semibold uppercase tracking-[.12em] text-brand">
            <ShieldCheck size={13} />
            {t("demoBadge")}
          </span>
        </div>

        <div ref={listRef} className="flex-1 overflow-y-auto px-4 py-6 sm:px-8 sm:py-8" aria-label="Demo messages">
          {messages.length === 0 ? (
            <div className="mx-auto flex min-h-[420px] max-w-2xl flex-col justify-center">
              <span className="mb-5 inline-flex w-fit items-center gap-2 rounded-full border border-line bg-panel px-3 py-1.5 text-[11px] font-semibold uppercase tracking-[.12em] text-brand">
                <Sparkles size={13} />
                {t("demoBadge")}
              </span>
              <h3 className="max-w-xl text-3xl font-medium leading-tight tracking-[-0.04em] sm:text-[42px]">{t("empty")}</h3>
              <p className="mt-4 max-w-lg text-sm leading-6 text-muted">{t("demoEmptyHelp")}</p>
              <div className="mt-7 grid gap-2 sm:grid-cols-2">
                {["How many days of paid leave do employees get?", "How many days a week can I work from home?"].map((starter) => (
                  <button
                    key={starter}
                    className="surface-soft flex min-h-14 items-center justify-between gap-3 px-4 text-left text-sm transition-colors hover:border-brand/40 hover:bg-brand-tint"
                    onClick={() => {
                      setQuestion(starter);
                      queryBox.current?.focus();
                    }}
                  >
                    <span>{starter}</span>
                    <ArrowUp size={15} className="rotate-45 text-muted" />
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-[800px] space-y-7">
              {messages.map((message) => (
                <article key={message.id} className={message.role === "user" ? "ml-auto max-w-[82%]" : "max-w-full"}>
                  <div className="mb-2 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[.12em] text-muted">
                    {message.role === "user" ? (
                      <span className="ml-auto">{t("you")}</span>
                    ) : (
                      <>
                        <span className="grid h-6 w-6 place-items-center rounded-lg bg-brand-tint text-brand">
                          <Sparkles size={13} />
                        </span>
                        <span>Sagefield</span>
                        {message.state === "retrieving" && <span className="font-normal normal-case tracking-normal">· {t("retrieving")}</span>}
                        {message.state === "generating" && <span className="font-normal normal-case tracking-normal">· {t("generating")}</span>}
                        {message.state === "streaming" && <span className="font-normal normal-case tracking-normal">· {t("streaming")}</span>}
                      </>
                    )}
                  </div>
                  <div
                    className={
                      message.role === "user"
                        ? "rounded-2xl rounded-tr-md bg-brand px-4 py-3 text-sm leading-6 text-white dark:text-[#10261c]"
                        : `prose-safe text-sm leading-7 ${message.state === "refused" || message.state === "error" ? "rounded-2xl border border-[#e7d9bc] bg-[#fcf8ef] p-4 text-[#55452d] dark:bg-[#302a1d] dark:text-[#e8d8b9]" : "px-1 py-1"}`
                    }
                  >
                    {message.role === "user" ? (
                      <p className="whitespace-pre-wrap">{message.content}</p>
                    ) : (
                      <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ img: () => null }}>
                        {message.content}
                      </ReactMarkdown>
                    )}
                  </div>
                  {message.role === "assistant" && message.citations.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2" aria-label={t("citations")}>
                      {message.citations.map((item, index) => (
                        <button
                          key={item.chunk_id}
                          className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-line bg-panel px-2.5 text-xs text-muted hover:border-brand/50 hover:text-brand"
                          onClick={() => setOpenCitation(openCitation === item.chunk_id ? null : item.chunk_id)}
                        >
                          <span className="grid h-4 w-4 place-items-center rounded-full bg-brand-tint text-[10px] font-bold text-brand">{index + 1}</span>
                          <span className="max-w-48 truncate">
                            {item.filename}
                            {item.page ? ` · p. ${item.page}` : ""}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}
                  {message.role === "assistant" && message.citations.some((item) => item.chunk_id === openCitation) && (
                    <div className="mt-3 rounded-xl border border-line bg-panel-soft p-4 text-sm">
                      {message.citations
                        .filter((item) => item.chunk_id === openCitation)
                        .map((item) => (
                          <div key={item.chunk_id}>
                            <p className="text-xs font-semibold uppercase tracking-[.12em] text-muted">
                              {item.filename}
                              {item.page ? ` · p. ${item.page}` : ""}
                              {item.section ? ` · ${item.section}` : ""}
                            </p>
                            <p className="mt-2 border-l-2 border-brand/40 pl-3 text-sm leading-6 text-ink">{item.quote}</p>
                          </div>
                        ))}
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
          {error && (
            <div role="alert" className="mx-auto mt-5 max-w-[800px] rounded-xl border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
              {error}
            </div>
          )}
        </div>

        <div className="sticky bottom-0 border-t border-line bg-panel/95 px-4 py-4 backdrop-blur-lg sm:px-8 sm:py-5">
          <form
            className="mx-auto max-w-[820px]"
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              void sendQuestion();
            }}
          >
            <div className="rounded-[1.2rem] border border-line bg-panel p-2 shadow-[0_8px_28px_rgba(26,54,39,.07)] focus-within:border-brand/50 focus-within:ring-2 focus-within:ring-brand/10">
              <textarea
                ref={queryBox}
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={onComposerKey}
                rows={2}
                maxLength={8000}
                placeholder={t("demoPlaceholder")}
                aria-label={t("demoPlaceholder")}
                className="max-h-40 min-h-12 w-full resize-y bg-transparent px-3 py-2 text-sm leading-6 outline-none placeholder:text-muted/80"
              />
              <div className="flex items-center justify-between gap-2 px-1 pb-0.5">
                <p className="text-[11px] text-muted">{t("demoScopeNote")}</p>
                <button type="submit" className="primary-button !min-h-10 !rounded-xl !px-3.5" disabled={busy || !question.trim()} aria-label={t("send")}>
                  {busy ? <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white dark:border-t-[#10261c]" /> : <ArrowUp size={17} />}
                </button>
              </div>
            </div>
            <p className="mt-2 text-center text-[10px] text-muted">{t("demoFooter")}</p>
          </form>
        </div>
      </section>
      <div className="mt-4 flex items-center justify-center gap-2 rounded-2xl border border-[#e6dcc8] bg-[#fbf7ee] p-4 text-[#5c513f] dark:border-[#574b35] dark:bg-[#29251d] dark:text-[#d9cba9]">
        <BookOpenCheck size={15} />
        <p className="text-xs font-semibold">{t("demoFooter")}</p>
      </div>
    </div>
  );
}
