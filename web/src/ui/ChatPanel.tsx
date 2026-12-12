import { Fragment, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { Activity, AgentInfo, AssistantStatus, ChatTurn, TurnRating } from "../assistant";
import { RateBar } from "./Rating";

const SUGGESTIONS = [
  "A play table for my 4-year-old, around 80 cm long",
  "A desk for two monitors, 140 cm wide",
  "A bench for the hallway to sit on while putting on shoes",
  "A bookshelf for an 80 cm wide alcove",
];

export const FALLBACK_AGENT: AgentInfo = { id: "designer", name: "Designer", color: "#3f6b4f", role: "" };

export function AgentAvatar({ agent, size = 20, busy = false }: { agent: AgentInfo; size?: number; busy?: boolean }) {
  return (
    <span
      className={"avatar" + (busy ? " busy" : "")}
      style={{ background: agent.color, width: size, height: size, fontSize: size * 0.5 }}
      title={`${agent.name}${agent.role ? ` · ${agent.role}` : ""}`}
    >
      {agent.name[0]}
    </span>
  );
}

/** Paragraphs, bullet and numbered lists, **bold** and `code`; everything else is plain text. */
export function RichText({ text }: { text: string }) {
  const inline = (s: string): ReactNode[] =>
    s.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
      if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <b key={i}>{part.slice(2, -2)}</b>;
      if (part.startsWith("`") && part.endsWith("`") && part.length > 2) return <code key={i}>{part.slice(1, -1)}</code>;
      return <Fragment key={i}>{part}</Fragment>;
    });
  // Runs of list lines become lists; other lines become paragraphs.
  const BULLET = /^\s*([-*•]|\d+[.)])\s+/;
  const runs: { list: boolean; lines: string[] }[] = [];
  for (const line of text.trim().split("\n")) {
    if (!line.trim()) {
      runs.push({ list: false, lines: [] });
      continue;
    }
    const list = BULLET.test(line);
    const last = runs[runs.length - 1];
    if (last && last.list === list && last.lines.length) last.lines.push(line);
    else runs.push({ list, lines: [line] });
  }
  return (
    <>
      {runs
        .filter((r) => r.lines.length)
        .map((r, i) => {
          if (r.list) {
            const items = r.lines.map((l, j) => <li key={j}>{inline(l.replace(BULLET, ""))}</li>);
            return /^\s*\d/.test(r.lines[0]) ? <ol key={i}>{items}</ol> : <ul key={i}>{items}</ul>;
          }
          return (
            <p key={i}>
              {r.lines.map((l, j) => (
                <Fragment key={j}>
                  {j > 0 && <br />}
                  {inline(l.replace(/^#+\s*/, ""))}
                </Fragment>
              ))}
            </p>
          );
        })}
    </>
  );
}

function WorkLog({ turn, agents }: { turn: ChatTurn; agents: Map<string, AgentInfo> }) {
  const [open, setOpen] = useState(false);
  if (!turn.activity.length) return null;
  const who = (a: Activity) => agents.get(a.agent) ?? FALLBACK_AGENT;
  const expanded = open || turn.streaming;
  const team = turn.activity.filter((a) => a.agent !== "designer");
  const summary = [
    team.length ? `Worked with ${team.length} agent${team.length > 1 ? "s" : ""}` : "Designer",
    turn.notes ? `${turn.notes} note${turn.notes > 1 ? "s" : ""}` : "",
    turn.fixes ? `${turn.fixes} fix${turn.fixes > 1 ? "es" : ""}` : "",
  ].filter(Boolean);
  return (
    <div className={"worklog" + (expanded ? " open" : "")}>
      {!turn.streaming && (
        <button className="worklog-toggle" onClick={() => setOpen(!open)} aria-expanded={open}>
          <span className="worklog-avatars">
            {turn.activity.slice(0, 5).map((a) => (
              <AgentAvatar key={a.agent} agent={who(a)} size={18} />
            ))}
          </span>
          <span className="worklog-summary">{summary.join(" · ")}</span>
          <span className="chev" aria-hidden>
            {open ? "−" : "+"}
          </span>
        </button>
      )}
      {expanded && (
        <ul className="worklog-lines">
          {turn.activity.map((a) => (
            <li key={a.agent} className={a.status}>
              <AgentAvatar agent={who(a)} size={18} busy={a.status === "working" && !!turn.streaming} />
              <span className="worklog-name">{who(a).name}</span>
              <span className="worklog-label">{a.label}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Welcome({
  status, onSend, onManual,
}: {
  status: AssistantStatus | null;
  onSend: (text: string) => void;
  onManual: () => void;
}) {
  const off = status !== null && !status.available;
  return (
    <div className="welcome">
      <svg viewBox="0 0 32 32" width="34" height="34" aria-hidden className="welcome-mark">
        <rect x="3" y="9" width="26" height="4" rx="1.5" fill="#b7834f" />
        <rect x="6" y="13" width="4" height="14" rx="1.5" fill="#9c6c3c" />
        <rect x="22" y="13" width="4" height="14" rx="1.5" fill="#9c6c3c" />
      </svg>
      <h1>What would you like to build?</h1>
      <p className="welcome-sub">
        Describe it in your own words. The design team turns it into a solid-wood piece, checks it against the safety
        rules, and works out what to buy and how to build it.
      </p>
      {off ? (
        <div className="notice">
          <b>Chat is not set up on this server.</b>
          <div className="notice-text">
            <RichText text={status!.reason} />
          </div>
          <button className="btn" onClick={onManual}>
            Design by hand
          </button>
        </div>
      ) : (
        <div className="suggestions">
          {SUGGESTIONS.map((s) => (
            <button key={s} className="suggestion" onClick={() => onSend(s)} disabled={!status}>
              {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function ChatPanel({
  status, turns, busy, onSend, onStop, onReset, onManual, onRate, about, onClearAbout,
}: {
  status: AssistantStatus | null;
  turns: ChatTurn[];
  busy: boolean;
  onSend: (text: string) => void;
  /** The part selected in the 3D view: messages are about it until it is cleared. */
  about?: string | null;
  onClearAbout?: () => void;
  onStop: () => void;
  onReset: () => void;
  onManual: () => void;
  onRate: (turnId: string, rating: TurnRating) => void;
}) {
  const [draft, setDraft] = useState("");
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const agents = new Map((status?.agents ?? []).map((a) => [a.id, a]));
  const off = status !== null && !status.available;
  const pinned = useRef(true);

  // Follow the reply as it streams, unless the reader scrolled up.
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && pinned.current) el.scrollTop = el.scrollHeight;
  }, [turns]);

  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [draft]);

  const submit = () => {
    if (!draft.trim() || busy || off) return;
    onSend(draft);
    setDraft("");
    pinned.current = true;
  };

  return (
    <section className="chat" aria-label="Chat with the design team">
      <div className="chat-head">
        <div className="team" aria-label="Design team">
          {(status?.agents.length ? status.agents : [FALLBACK_AGENT]).map((a) => (
            <AgentAvatar key={a.id} agent={a} size={22} />
          ))}
        </div>
        <span className="chat-title">Design team</span>
        {turns.length > 0 && (
          <button className="btn ghost small" onClick={onReset} disabled={busy}>
            New chat
          </button>
        )}
      </div>
      <div
        className="chat-scroll"
        ref={scroller}
        onScroll={(e) => {
          const el = e.currentTarget;
          pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
        }}
      >
        {turns.length === 0 ? (
          <Welcome status={status} onSend={onSend} onManual={onManual} />
        ) : (
          <div className="messages">
            {turns.map((t) =>
              t.role === "user" ? (
                <div key={t.id} className="msg user">
                  {t.about && <span className="msg-about">{t.about}</span>}
                  {t.text}
                </div>
              ) : (
                <div key={t.id} className={"msg assistant" + (t.streaming ? " streaming" : "")}>
                  <WorkLog turn={t} agents={agents} />
                  {t.text ? (
                    <div className="msg-text">
                      <RichText text={t.text} />
                    </div>
                  ) : (
                    t.streaming && !t.activity.length && <div className="thinking">Thinking</div>
                  )}
                  {t.error && <div className="msg-error">{t.error}</div>}
                  {!t.streaming && !t.error && t.generationId && (
                    <RateBar generationId={t.generationId} rating={t.rating} onRated={(r) => onRate(t.id, r)} />
                  )}
                </div>
              ),
            )}
          </div>
        )}
      </div>
      <div className="composer-wrap">
        {about && !off && (
          <div className="composer-about">
            <span>
              About <b>{about}</b>: “this” means this part
            </span>
            {onClearAbout && (
              <button onClick={onClearAbout} aria-label="Clear the selected part" title="Clear">
                ×
              </button>
            )}
          </div>
        )}
        <div className={"composer" + (off ? " off" : "")}>
          <textarea
            ref={input}
            rows={1}
            value={draft}
            disabled={off}
            placeholder={
              off
                ? "Chat is not available here"
                : about
                  ? `Ask about the ${about.toLowerCase()}…`
                  : turns.length
                    ? "Ask for a change…"
                    : "Describe what you want to build…"
            }
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                submit();
              }
            }}
            aria-label="Message"
          />
          {busy ? (
            <button className="send stop" onClick={onStop} aria-label="Stop">
              <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden>
                <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />
              </svg>
            </button>
          ) : (
            <button className="send" onClick={submit} disabled={!draft.trim() || off} aria-label="Send">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                <path d="M12 19V5M6 11l6-6 6 6" />
              </svg>
            </button>
          )}
        </div>
        <div className="composer-note">Every design is checked against the project's safety rules. Prices are indicative.</div>
      </div>
    </section>
  );
}
