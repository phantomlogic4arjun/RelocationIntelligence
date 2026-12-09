import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import {
  addInvestigationMessage,
  createInvestigation,
  createInvestigationEventSource,
  getGeographies,
  getHealth,
  getInvestigation,
  getInvestigations,
  getModels,
  getProviders,
  runInvestigation,
} from "../services/api";
import type {
  Investigation,
  InvestigationEvent,
  InvestigationListItem,
} from "../types/investigation";
import type { Geography } from "../types/geography";
import type { ProviderStatus } from "../types/llm";

type ConnectionState = "connecting" | "connected" | "disconnected";

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

function eventLabel(event: InvestigationEvent): string {
  const labels: Record<string, string> = {
    message: "Message",
    assignment: "Assignment",
    evidence_request: "Evidence request",
    evidence_response: "Evidence received",
    evaluation: "Evaluation",
    challenge: "Challenge",
    reasoning_summary: "Reasoning summary",
    decision: "Decision",
    status: "Status",
    summary: "Research snapshot",
  };
  return labels[event.event_type] ?? event.event_type.replaceAll("_", " ");
}

function actorLabel(event: InvestigationEvent): string {
  if (event.actor_type === "human") return "You";
  if (event.actor_type === "orchestrator") return "Orchestrator";
  if (event.actor_type === "system") return "System";
  return event.actor_name;
}

function isConversationEvent(event: InvestigationEvent): boolean {
  return (
    event.actor_type === "human" ||
    ["message", "reasoning_summary", "decision", "summary"].includes(event.event_type)
  );
}

type SnapshotCategory = {
  name: string;
  status: string;
  summary: string;
};

type InvestigationSnapshot = {
  place: string;
  overview: string;
  categories: SnapshotCategory[];
  key_consideration: string;
  evidence_gaps: string[];
  data_limitations: string[];
};

function getInvestigationSnapshot(
  event: InvestigationEvent,
): InvestigationSnapshot | null {
  const raw = event.payload.summary;
  if (!raw || typeof raw !== "object") return null;

  const value = raw as Record<string, unknown>;
  if (
    typeof value.overview !== "string" ||
    !Array.isArray(value.categories)
  ) {
    return null;
  }

  const categories: SnapshotCategory[] = value.categories.filter(
    (item): item is SnapshotCategory =>
      Boolean(item) &&
      typeof item === "object" &&
      typeof (item as SnapshotCategory).name === "string" &&
      typeof (item as SnapshotCategory).status === "string" &&
      typeof (item as SnapshotCategory).summary === "string",
  );

  return {
    place: typeof value.place === "string" ? value.place : "Research snapshot",
    overview: value.overview,
    categories,
    key_consideration:
      typeof value.key_consideration === "string"
        ? value.key_consideration
        : "Review the underlying evidence before making a decision.",
    evidence_gaps: Array.isArray(value.evidence_gaps)
      ? value.evidence_gaps.filter(
          (item): item is string => typeof item === "string",
        )
      : [],
    data_limitations: Array.isArray(value.data_limitations)
      ? value.data_limitations.filter(
          (item): item is string => typeof item === "string",
        )
      : [],
  };
}

function resolveGeography(
  place: string,
  results: Geography[],
): Geography | null {
  const normalized = place.trim().toLocaleLowerCase();
  const exact = results.filter(
    (item) => item.name.trim().toLocaleLowerCase() === normalized,
  );

  if (exact.length === 1) return exact[0];
  if (results.length === 1) return results[0];
  return null;
}

function App() {
  const [investigations, setInvestigations] = useState<InvestigationListItem[]>([]);
  const [active, setActive] = useState<Investigation | null>(null);
  const [question, setQuestion] = useState("");
  const [, setLoadingList] = useState(true);
  const [loadingInvestigation, setLoadingInvestigation] = useState(false);
  const [sending, setSending] = useState(false);
  const [running, setRunning] = useState(false);
  const [apiOnline, setApiOnline] = useState(false);
  const [connection, setConnection] = useState<ConnectionState>("disconnected");
  const [error, setError] = useState("");
  const [locationNotice, setLocationNotice] = useState("");
  const [mobileActivityOpen, setMobileActivityOpen] = useState(false);

  // Provider and model use the configured backend defaults.
  // They are deliberately not part of the primary workspace UI.
  const [provider, setProvider] = useState("ollama");
  const [model, setModel] = useState("");
  const [providers, setProviders] = useState<ProviderStatus[]>([]);
  const [, setModels] = useState<Awaited<ReturnType<typeof getModels>>>([]);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [modelError, setModelError] = useState("");

  const eventSourceRef = useRef<EventSource | null>(null);
  const conversationEndRef = useRef<HTMLDivElement | null>(null);

  const refreshInvestigations = useCallback(async () => {
    const result = await getInvestigations();
    setInvestigations(result.items);
  }, []);

  useEffect(() => {
    let mounted = true;

    Promise.all([getHealth(), getInvestigations()])
      .then(([, result]) => {
        if (!mounted) return;
        setApiOnline(true);
        setInvestigations(result.items);
      })
      .catch((reason: unknown) => {
        if (!mounted) return;
        setApiOnline(false);
        setError(reason instanceof Error ? reason.message : "Backend unavailable.");
      })
      .finally(() => {
        if (mounted) setLoadingList(false);
      });

    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    let mounted = true;

    getProviders()
      .then((result) => {
        if (!mounted) return;
        setProviders(result);

        const preferred =
          result.find((item) => item.provider === "ollama" && item.configured) ??
          result.find((item) => item.configured);

        if (preferred) setProvider(preferred.provider);
        else setModelError("No configured model provider is available.");
      })
      .catch((reason: unknown) => {
        if (mounted) {
          setModelError(
            reason instanceof Error
              ? reason.message
              : "Unable to load model settings.",
          );
        }
      });

    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    let mounted = true;
    const selectedProvider = providers.find((item) => item.provider === provider);

    setModels([]);
    setModel("");
    setModelError("");

    if (!selectedProvider?.configured) {
      setModelsLoading(false);
      if (providers.length > 0) {
        setModelError("The configured model provider is unavailable.");
      }
      return;
    }

    setModelsLoading(true);

    getModels(provider)
      .then((result) => {
        if (!mounted) return;

        setModels(result);

        const preferred = selectedProvider.default_model;
        const match = result.find((item) => item.id === preferred);
        const fallback =
          provider === "ollama"
            ? result.find((item) => item.id === "qwen3:8b")?.id
            : result[0]?.id;

        const selected = match?.id ?? fallback ?? "";
        setModel(selected);

        if (!result.length || !selected) {
          setModelError("No usable model is available from the configured provider.");
        }
      })
      .catch((reason: unknown) => {
        if (mounted) {
          setModelError(
            reason instanceof Error ? reason.message : "Unable to discover models.",
          );
        }
      })
      .finally(() => {
        if (mounted) setModelsLoading(false);
      });

    return () => {
      mounted = false;
    };
  }, [provider, providers]);

  const openInvestigation = useCallback(async (id: string) => {
    eventSourceRef.current?.close();
    setConnection("disconnected");
    setLoadingInvestigation(true);
    setError("");
    setLocationNotice("");

    try {
      const result = await getInvestigation(id);
      setActive(result);
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Unable to open investigation.",
      );
    } finally {
      setLoadingInvestigation(false);
    }
  }, []);

  useEffect(() => {
    if (!active) return;

    const lastEventId = active.events.at(-1)?.id;
    const source = createInvestigationEventSource(active.id, lastEventId);
    eventSourceRef.current = source;
    setConnection("connecting");

    source.onopen = () => setConnection("connected");
    source.onerror = () => setConnection("disconnected");

    source.addEventListener("investigation_event", (rawEvent: Event) => {
      const message = rawEvent as MessageEvent<string>;

      try {
        const incoming = JSON.parse(message.data) as InvestigationEvent;

        setActive((current) => {
          if (!current || current.id !== active.id) return current;
          if (current.events.some((item) => item.id === incoming.id)) return current;

          const nextStatus =
            incoming.event_type === "status" &&
            typeof incoming.payload.status === "string"
              ? incoming.payload.status
              : current.status;

          return {
            ...current,
            status: nextStatus,
            events: [...current.events, incoming].sort(
              (a, b) =>
                new Date(a.created_at).getTime() -
                  new Date(b.created_at).getTime() ||
                a.id.localeCompare(b.id),
            ),
          };
        });
      } catch {
        setError("Received an invalid event from the investigation stream.");
      }
    });

    return () => {
      source.close();
      if (eventSourceRef.current === source) eventSourceRef.current = null;
    };
  }, [active?.id]);

  useEffect(() => {
    conversationEndRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "end",
    });
  }, [active?.events.length]);

  async function executeInvestigation(id: string) {
    if (!model.trim()) {
      throw new Error(modelError || "No configured model is ready.");
    }

    setRunning(true);
    try {
      await runInvestigation(id, provider, model.trim());

      setActive((current) =>
        current && current.id === id ? { ...current, status: "queued" } : current,
      );

      await refreshInvestigations();
    } finally {
      setRunning(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const trimmed = question.trim();
    if (!trimmed || sending || running || modelsLoading || !model) return;

    setSending(true);
    setError("");
    setLocationNotice("");

    try {
      let investigationId: string;

      if (active) {
        const rawIds = active.input_json.geography_ids;
        const geographyIds = Array.isArray(rawIds)
          ? rawIds.filter((value): value is string => typeof value === "string")
          : [];

        const createdEvent = await addInvestigationMessage(active.id, trimmed, {
          geography_ids: geographyIds,
        });

        setActive((current) => {
          if (!current || current.id !== active.id) return current;
          if (current.events.some((item) => item.id === createdEvent.id)) return current;

          return {
            ...current,
            status: ["awaiting_review", "failed"].includes(current.status)
              ? "draft"
              : current.status,
            events: [...current.events, createdEvent],
          };
        });

        investigationId = active.id;
      } else {
        const normalizedPlace = trimmed.trim().toLocaleLowerCase();

        // Prefer exact state matches. Multiple vintages are valid because
        // different datasets may reference different geography vintages.
        const stateMatches = await getGeographies(trimmed, "state").catch(
          () => [],
        );
        const exactStates = stateMatches.filter(
          (item) =>
            item.name.trim().toLocaleLowerCase() === normalizedPlace,
        );

        let geographyIds: string[] = [];
        let matchedName = "";

        if (exactStates.length > 0) {
          geographyIds = [...new Set(exactStates.map((item) => item.id))];
          matchedName = exactStates[0].name;
        } else {
          const matches = await getGeographies(trimmed).catch(() => []);
          const geography = resolveGeography(trimmed, matches);

          if (geography) {
            geographyIds = [geography.id];
            matchedName = geography.name;
          }
        }

        const created = await createInvestigation({
          name: trimmed,
          question:
            `Investigate relocation to ${trimmed}. ` +
            "Assess the available evidence, explain important trade-offs, " +
            "and identify meaningful data limitations.",
          context: {
            place: trimmed,
            geography_ids: geographyIds,
          },
        });

        setActive(created);
        investigationId = created.id;

        setLocationNotice(
          geographyIds.length > 0
            ? `Location matched: ${matchedName} (${geographyIds.length} geography record${geographyIds.length === 1 ? "" : "s"})`
            : "The place was saved as entered. No exact database geography could be matched automatically.",
        );

        await refreshInvestigations();
      }

      setQuestion("");
      await executeInvestigation(investigationId);
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Unable to submit the investigation.",
      );
    } finally {
      setSending(false);
    }
  }

  async function handleRetry() {
    if (!active || running || !model) return;

    setError("");
    try {
      await executeInvestigation(active.id);
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Unable to start the investigation.",
      );
    }
  }

  function startNewInvestigation() {
    eventSourceRef.current?.close();
    setActive(null);
    setQuestion("");
    setError("");
    setLocationNotice("");
    setConnection("disconnected");
    setMobileActivityOpen(false);
  }

  async function handleSelect(id: string) {
    await openInvestigation(id);
    setMobileActivityOpen(false);
  }

  const events = active?.events ?? [];
  const conversationEvents = events.filter(isConversationEvent);
  const latestHumanEvent = [...events]
    .reverse()
    .find((item) => item.actor_type === "human");
  const latestSummaryEvent = [...events]
    .reverse()
    .find((item) => item.event_type === "summary");
  const summaryRequiredForLatestRun = Boolean(
    latestHumanEvent &&
    events.some(
      (item) =>
        item.event_type === "status" &&
        item.payload.summary_required === true &&
        new Date(item.created_at).getTime() >
          new Date(latestHumanEvent.created_at).getTime(),
    ),
  );
  const summaryPending = Boolean(
    summaryRequiredForLatestRun &&
    latestHumanEvent &&
    (!latestSummaryEvent ||
      new Date(latestSummaryEvent.created_at).getTime() <
        new Date(latestHumanEvent.created_at).getTime()),
  );
  const investigationInProgress = Boolean(
    active && ["queued", "running"].includes(active.status),
  );
  const composerLocked = Boolean(
    investigationInProgress || summaryPending,
  );
  const busy = sending || running;
  const canSubmit = Boolean(
    question.trim() &&
      !busy &&
      !composerLocked &&
      !modelsLoading &&
      model &&
      apiOnline,
  );

  return (
    <div className="workspace-shell">
      <header className="workspace-header">
        <a className="brand" href="/" aria-label="Relocation Intelligence home">
          <span className="brand-symbol">R</span>
          <span className="brand-wordmark">
            relocation<span>.</span>
          </span>
        </a>

        <div className="header-tagline">Find the place that fits your life.</div>

        <div className="header-actions">
          {investigations.length > 0 && (
            <select
              className="recent-select"
              aria-label="Open a recent investigation"
              value={active?.id ?? ""}
              onChange={(event) => {
                if (event.target.value) void handleSelect(event.target.value);
              }}
            >
              <option value="">Recent investigations</option>
              {investigations.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name || item.description || "Untitled investigation"}
                </option>
              ))}
            </select>
          )}

          <button className="new-button" type="button" onClick={startNewInvestigation}>
            New
          </button>

          <span className="header-status" title={apiOnline ? "Backend connected" : "Backend unavailable"}>
            <span className={`status-dot ${apiOnline ? "online" : "offline"}`} />
            {apiOnline ? "Connected" : "Offline"}
          </span>
        </div>
      </header>

      <main className="workspace-main">
        <section className="chat-pane">
          <div className="chat-heading">
            <div>
              <div className="eyebrow">
                {active ? "YOUR INVESTIGATION" : "RELOCATION INTELLIGENCE"}
              </div>
              <h1>
                {active?.name || active?.description || "Where should your next chapter begin?"}
              </h1>
            </div>

            <button
              className="activity-toggle"
              type="button"
              onClick={() => setMobileActivityOpen((value) => !value)}
            >
              Team activity
            </button>
          </div>

          <div className="conversation-scroll">
            {!active && !loadingInvestigation ? (
              <div className="welcome-state">
                <div className="welcome-mark">R</div>
                <div className="eyebrow">A MORE INFORMED MOVE</div>
                <h2>
                  Find a place
                  <br />
                  <em>that feels right.</em>
                </h2>
                <p>
                  Start with a city, region, or place. Your research team will
                  investigate the available evidence and bring important findings
                  back here.
                </p>
                <div className="welcome-note">
                  Humans decide. Evidence informs.
                </div>
              </div>
            ) : loadingInvestigation ? (
              <div className="empty-loading">Opening investigation…</div>
            ) : conversationEvents.length === 0 ? (
              <div className="conversation-placeholder">
                <span className="placeholder-mark">◎</span>
                <p>
                  Your investigation has been created. Findings and messages will
                  appear here as they are recorded.
                </p>
              </div>
            ) : (
              <div className="message-list">
                {conversationEvents.map((item) => {
                  const snapshot =
                    item.event_type === "summary"
                      ? getInvestigationSnapshot(item)
                      : null;

                  if (item.event_type === "summary" && snapshot) {
                    return (
                      <article className="message-card summary-card" key={item.id}>
                        <div className="summary-heading">
                          <div>
                            <div className="eyebrow">INITIAL RESEARCH SNAPSHOT</div>
                            <h2>{snapshot.place}</h2>
                          </div>
                          <span className="summary-complete">Research complete</span>
                        </div>

                        <p className="summary-overview">{snapshot.overview}</p>

                        <div className="summary-categories">
                          {snapshot.categories.map((category) => (
                            <div className="summary-category" key={category.name}>
                              <div className="summary-category-heading">
                                <strong>{category.name}</strong>
                                <span>{category.status}</span>
                              </div>
                              <p>{category.summary}</p>
                            </div>
                          ))}
                        </div>

                        <div className="summary-consideration">
                          <strong>Key consideration</strong>
                          <p>{snapshot.key_consideration}</p>
                        </div>

                        {snapshot.evidence_gaps.length > 0 && (
                          <div className="summary-gaps">
                            <strong>Evidence gaps</strong>
                            <ul>
                              {snapshot.evidence_gaps.map((gap) => (
                                <li key={gap}>{gap}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {snapshot.data_limitations.length > 0 && (
                          <details className="summary-limitations">
                            <summary>
                              Additional data limitations ({snapshot.data_limitations.length})
                            </summary>
                            <ul>
                              {snapshot.data_limitations.map((limitation) => (
                                <li key={limitation}>{limitation}</li>
                              ))}
                            </ul>
                          </details>
                        )}

                        <div className="summary-disclaimer">
                          Evidence snapshot only. No relocation recommendation has been approved.
                        </div>
                        <div className="message-meta summary-timestamp">
                          <strong>Orchestrator</strong>
                          <time dateTime={item.created_at}>{formatDate(item.created_at)}</time>
                        </div>
                      </article>
                    );
                  }

                  return (
                    <article
                      className={`message-card ${
                        item.actor_type === "human" ? "human-message" : "agent-message"
                      }`}
                      key={item.id}
                    >
                      <div className="message-meta">
                        <strong>{actorLabel(item)}</strong>
                        <time dateTime={item.created_at}>{formatDate(item.created_at)}</time>
                      </div>
                      <p>{item.message}</p>
                      {item.reason && <div className="message-reason">{item.reason}</div>}
                    </article>
                  );
                })}
                <div ref={conversationEndRef} />
              </div>
            )}
          </div>

          {locationNotice && <div className="location-notice">{locationNotice}</div>}
          {error && <div className="inline-error" role="alert">{error}</div>}

          {modelError && !model && (
            <div className="inline-error" role="status">
              Research cannot start: {modelError}
            </div>
          )}

          <form className="composer" onSubmit={handleSubmit}>
            <label className="composer-label" htmlFor="question-input">
              {active ? "Continue the conversation" : "Where are you considering moving?"}
            </label>

            <div className="composer-input-row">
              <textarea
                id="question-input"
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder={
                  active
                    ? "Ask a question or tell the team what matters to you…"
                    : "Enter a city, region, or place…"
                }
                rows={active ? 2 : 1}
                maxLength={10000}
                disabled={busy || composerLocked || modelsLoading || !model}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    event.currentTarget.form?.requestSubmit();
                  }
                }}
              />

              <button className="send-button" type="submit" disabled={!canSubmit}>
                {sending
                  ? "Sending…"
                  : running
                    ? "Starting…"
                    : composerLocked
                      ? "Researching…"
                      : active
                        ? "Send"
                        : "Investigate"}
                <span aria-hidden="true">→</span>
              </button>
            </div>

            <div className="composer-footer">
              <span>
                {modelsLoading
                  ? "Preparing your research team…"
                  : running
                    ? "Starting the investigation…"
                    : "Agents research and explain. You make the decision."}
              </span>
              <span className="composer-hint">Enter to send · Shift + Enter for a new line</span>
            </div>
          </form>
        </section>

        <aside className={`activity-pane ${mobileActivityOpen ? "activity-open" : ""}`}>
          <div className="activity-heading">
            <div>
              <div className="eyebrow">THE RESEARCH TEAM</div>
              <h2>Team activity</h2>
            </div>

            <span className={`connection-pill ${connection}`}>
              <span className="status-dot" />
              {connection === "connected"
                ? "Live"
                : connection === "connecting"
                  ? "Connecting"
                  : "Offline"}
            </span>
          </div>

          {!active ? (
            <div className="activity-empty">
              <div className="activity-empty-icon">◎</div>
              <strong>Your research team is ready</strong>
              <p>
                Once you enter a place, the orchestrator and specialist agents'
                recorded activity will appear here.
              </p>
            </div>
          ) : (
            <>
              <div className="activity-context">
                <span className="context-label">INVESTIGATING</span>
                <p>{active.name || active.description || "Relocation research"}</p>
              </div>

              <div className="event-timeline">
                {events.length === 0 ? (
                  <p className="muted-copy">Waiting for recorded agent activity…</p>
                ) : (
                  events.map((item) => (
                    <article className="timeline-event" key={item.id}>
                      <div className={`timeline-marker ${item.actor_type}`} />
                      <div className="timeline-content">
                        <div className="timeline-topline">
                          <strong>{actorLabel(item)}</strong>
                          <time dateTime={item.created_at}>{formatDate(item.created_at)}</time>
                        </div>
                        <span className="event-type">{eventLabel(item)}</span>
                        <p>{item.message}</p>
                        {item.recipient && (
                          <span className="event-recipient">To: {item.recipient}</span>
                        )}
                      </div>
                    </article>
                  ))
                )}
              </div>

              <div className="execution-state">
                <span className={`state-indicator ${active.status}`} />
                <div>
                  <strong>
                    {running || active.status === "running"
                      ? "Research in progress"
                      : active.status === "queued"
                        ? "Research queued"
                        : active.status === "awaiting_review"
                          ? "Ready for your review"
                          : active.status === "failed"
                            ? "Research needs attention"
                            : "Investigation saved"}
                  </strong>
                  <p>
                    {active.status === "awaiting_review"
                      ? "Review the findings and evidence before making a decision."
                      : active.status === "failed"
                        ? "The investigation did not complete successfully."
                        : "Activity shown here comes from recorded investigation events."}
                  </p>
                  {["draft", "failed"].includes(active.status) && !running && (
                    <button
                      className="retry-button"
                      type="button"
                      onClick={() => void handleRetry()}
                      disabled={!model || modelsLoading}
                    >
                      Try again
                    </button>
                  )}
                </div>
              </div>
            </>
          )}

          <div className="activity-footer">
            <span>HUMAN OVERSIGHT</span>
            <span>You make the decision</span>
          </div>
        </aside>
      </main>
    </div>
  );
}

export default App;
