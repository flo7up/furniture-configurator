import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { splitNext, type Activity, type AgentInfo, type AssistantStatus, type ChatTurn, type TurnRating } from "../assistant";
import type { Choice, ChoiceSet } from "../choices";
import type { DesignSpec } from "../types";
import { ImageReadError, MAX_IMAGES, imageFiles, jpegUrl, prepareImage, type ChatImage } from "../images";
import { ChoiceCards } from "./ChoiceCards";
import { IconImage, IconUndo } from "./icons";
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
  // while the team works one line says what is happening now; the whole log opens afterwards on a tap
  const now = [...turn.activity].reverse().find((a) => a.status === "working") ?? turn.activity[turn.activity.length - 1];
  const lines = turn.streaming ? [now] : turn.activity;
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
          {lines.map((a) => (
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

/**
 * A reply in its fixed order: the text, the choice cards below it, then what the person might want next as
 * buttons. The cards arrive before the text is written; they still stand below it, where the text points.
 */
function ReplyBody({
  turn, busy, spec, onPick, onNext,
}: {
  turn: ChatTurn;
  busy: boolean;
  spec?: DesignSpec;
  onPick?: (set: ChoiceSet, choice: Choice) => void;
  /** Given for the newest reply only: a tap on a next step sends it as the person's message. */
  onNext?: (text: string) => void;
}) {
  const sets = turn.choices ?? [];
  const { body, next } = splitNext(turn.text);
  return (
    <>
      {body.trim() && (
        <div className="msg-text">
          <RichText text={body} />
        </div>
      )}
      {sets.map((set) => (
        <ChoiceCards key={set.id} set={set} spec={spec} disabled={busy || !onPick} onPick={(c) => onPick?.(set, c)} />
      ))}
      {onNext && !turn.streaming && next.length > 0 && (
        <div className="next-steps" role="group" aria-label="What next">
          {next.map((n) => (
            <button key={n} className="next-step" onClick={() => onNext(n)} disabled={busy}>
              {n}
            </button>
          ))}
        </div>
      )}
    </>
  );
}

function Welcome({
  status, onSend, onManual, onSteps, guided,
}: {
  status: AssistantStatus | null;
  onSend: (text: string) => void;
  onManual: () => void;
  /** The chat is not there and a piece is being designed: the way back to its steps. */
  onSteps?: () => void;
  /** The guided path is on: picking a piece is the first step, describing it the other way in. */
  guided: boolean;
}) {
  const off = status !== null && !status.available;
  return (
    <div className={"welcome" + (off && guided ? " no-chat" : "")}>
      <svg viewBox="0 0 32 32" width="34" height="34" aria-hidden className="welcome-mark">
        <rect x="3" y="9" width="26" height="4" rx="1.5" fill="#b7834f" />
        <rect x="6" y="13" width="4" height="14" rx="1.5" fill="#9c6c3c" />
        <rect x="22" y="13" width="4" height="14" rx="1.5" fill="#9c6c3c" />
      </svg>
      <h1>{off && guided && onSteps ? "The design chat" : "What would you like to build?"}</h1>
      <p className="welcome-sub">
        {off && guided && onSteps
          ? "Here a piece or a change is described in your own words, and the design team builds it. Your piece is in the steps: every choice there works without the chat."
          : off && guided
          ? "Pick a piece and go through it step by step: size, layout, wood and details. It becomes a solid-wood piece that is checked against the safety rules, with what to buy and how to build it."
          : guided
            ? "Pick a piece and go through it step by step, or describe it in your own words. Either way it becomes a solid-wood piece that is checked against the safety rules, with what to buy and how to build it."
            : "Describe it in your own words, or add a photo or sketch of a piece you like. The design team turns it into a solid-wood piece, checks it against the safety rules, and works out what to buy and how to build it."}
      </p>
      {off && guided ? (
        // The steps need no chat, so a chat that is not there is a side note, not the headline.
        <div className="chat-aside">
          {onSteps && (
            <button className="btn" onClick={onSteps}>
              ← Back to the steps
            </button>
          )}
          <p>
            {(onSteps ? "" : "Describing a piece in your own words is the design chat. ") +
              (status!.locked ? "In this demo the chat needs an access code." : "The chat is not set up on this server.")}
          </p>
          {status!.locked ? (
            <div className="chat-aside-links">
              <a className="link" href="/access?next=/">
                Enter a code
              </a>
              {status!.access_help && (
                <a className="link" href={status!.access_help} target="_blank" rel="noopener noreferrer">
                  Ask for a code
                </a>
              )}
            </div>
          ) : (
            <div className="chat-aside-text">
              <RichText text={status!.reason} />
            </div>
          )}
        </div>
      ) : off && status!.locked ? (
        <div className="notice">
          <b>The design chat needs an access code.</b>
          <div className="notice-text">
            <RichText text={status!.reason} />
          </div>
          <div className="notice-actions">
            <button className="btn" onClick={onManual}>
              Design by hand
            </button>
            <a className="btn ghost" href="/access?next=/">
              Enter a code
            </a>
            {status!.access_help && (
              <a className="btn ghost" href={status!.access_help} target="_blank" rel="noopener noreferrer">
                Ask for a code
              </a>
            )}
          </div>
        </div>
      ) : off ? (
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
  status, turns, busy, onSend, onStop, onReset, onManual, onRate, about, onClearAbout, spec, onPick, onRevert,
  rail, panel, panelKey, onGuide, onSteps,
}: {
  status: AssistantStatus | null;
  turns: ChatTurn[];
  busy: boolean;
  onSend: (text: string, images?: ChatImage[]) => void;
  /** The part selected in the 3D view: messages are about it until it is cleared. */
  about?: string | null;
  onClearAbout?: () => void;
  onStop: () => void;
  onReset: () => void;
  onManual: () => void;
  onRate: (turnId: string, rating: TurnRating) => void;
  /** The design as it is now: a choice card whose change is in it shows as picked. */
  spec?: DesignSpec;
  /** A tap on a choice card: put its change into the design, or take it back. */
  onPick?: (set: ChoiceSet, choice: Choice) => void;
  /** Put the design back to what it was before a reply changed it. */
  onRevert?: (before: DesignSpec) => void;
  /** The guided path: its rail above everything, and the step in view in place of the messages. */
  rail?: ReactNode;
  panel?: ReactNode;
  /** Names the step in view: another one is read from its top. */
  panelKey?: string;
  /** The path is switched off: the chat's head offers it. */
  onGuide?: () => void;
  /** The chat is not there and a piece is being designed: the way back to its steps. */
  onSteps?: () => void;
}) {
  const [draft, setDraft] = useState("");
  const [images, setImages] = useState<ChatImage[]>([]);
  const [preparing, setPreparing] = useState(0);
  const [imageError, setImageError] = useState("");
  const [dragging, setDragging] = useState(false);
  const [zoom, setZoom] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const agents = new Map((status?.agents ?? []).map((a) => [a.id, a]));
  const off = status !== null && !status.available;
  // Follow a new reply until the reader scrolls by hand.
  const follow = useRef(true);

  /** Scale new photos down and add them to the message, up to MAX_IMAGES. */
  const addImages = useCallback(
    async (files: File[]) => {
      if (!files.length || off) return;
      const room = MAX_IMAGES - images.length - preparing;
      setImageError(room < files.length ? `A message can carry ${MAX_IMAGES} images.` : "");
      const take = files.slice(0, Math.max(0, room));
      if (!take.length) return;
      setPreparing((n) => n + take.length);
      await Promise.all(
        take.map(async (file) => {
          try {
            const image = await prepareImage(file);
            setImages((all) => (all.length < MAX_IMAGES ? [...all, image] : all));
          } catch (e) {
            setImageError(e instanceof ImageReadError ? e.message : "This image could not be read.");
          } finally {
            setPreparing((n) => n - 1);
          }
        }),
      );
      input.current?.focus();
    },
    [images.length, preparing, off],
  );

  useEffect(() => {
    if (!zoom) return;
    const close = (e: KeyboardEvent) => e.key === "Escape" && setZoom(null);
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [zoom]);

  // Keep the person's last message at the top and let the reply grow below it: a reply is read from its
  // start, and its cards and next steps are in view when it is done. An empty chat shows its top.
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el || !follow.current) return;
    const asked = el.querySelectorAll<HTMLElement>(".msg.user");
    const last = asked[asked.length - 1];
    const bottom = el.scrollHeight - el.clientHeight;
    const top = last ? last.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - 10 : 0;
    el.scrollTop = Math.min(bottom, Math.max(0, top));
  }, [turns]);

  // Another step starts at its top (the browser would hold on to the button that was tapped).
  useLayoutEffect(() => {
    if (panelKey && scroller.current) scroller.current.scrollTop = 0;
  }, [panelKey]);

  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [draft]);

  const canSend = (!!draft.trim() || images.length > 0) && !preparing && !off;
  const submit = () => {
    if (!canSend || busy) return;
    onSend(draft, images.length ? images : undefined);
    setDraft("");
    setImages([]);
    setImageError("");
    follow.current = true;
  };
  const sendNext = (text: string) => {
    follow.current = true;
    onSend(text);
  };
  const lastId = turns.length ? turns[turns.length - 1].id : null;

  return (
    <section
      className={"chat" + (dragging ? " dragging" : "") + (panel ? " stepping" : "")}
      aria-label="Chat with the design team"
      onDragOver={(e) => {
        if (off || !Array.from(e.dataTransfer.types).includes("Files")) return;
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={(e) => {
        if (off) return;
        e.preventDefault();
        setDragging(false);
        void addImages(imageFiles(e.dataTransfer.files));
      }}
    >
      {rail}
      {!panel && (!rail || turns.length > 0) && (
        <div className={"chat-head" + (rail ? " under-rail" : "")}>
          <div className="team" aria-label="Design team">
            {(status?.agents.length ? status.agents : [FALLBACK_AGENT]).map((a) => (
              <AgentAvatar key={a.id} agent={a} size={22} />
            ))}
          </div>
          <span className="chat-title">Design team</span>
          <span className="chat-head-actions">
            {onGuide && (
              <button className="btn ghost small" onClick={onGuide} title="Go through the piece step by step">
                Step by step
              </button>
            )}
            {turns.length > 0 && (
              <button className="btn ghost small" onClick={onReset} disabled={busy}>
                New chat
              </button>
            )}
          </span>
        </div>
      )}
      <div
        className="chat-scroll"
        ref={scroller}
        onWheel={() => (follow.current = false)}
        onTouchMove={() => (follow.current = false)}
        onKeyDown={(e) => {
          if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End"].includes(e.key)) follow.current = false;
        }}
      >
        {panel ? (
          panel
        ) : turns.length === 0 ? (
          <Welcome status={status} onSend={sendNext} onManual={onManual} onSteps={onSteps} guided={!!rail} />
        ) : (
          <div className="messages">
            {turns.map((t) =>
              t.role === "user" ? (
                <div key={t.id} className="msg user">
                  {t.about && <span className="msg-about">{t.about}</span>}
                  {t.images && t.images.length > 0 && (
                    <div className={"msg-images" + (t.text ? "" : " alone")}>
                      {t.images.map((thumb, i) => (
                        <button key={i} onClick={() => setZoom(thumb)} aria-label={`Show reference image ${i + 1}`}>
                          <img src={jpegUrl(thumb)} alt="" />
                        </button>
                      ))}
                    </div>
                  )}
                  {t.text}
                </div>
              ) : (
                <div key={t.id} className={"msg assistant" + (t.streaming ? " streaming" : "")}>
                  <WorkLog turn={t} agents={agents} />
                  {t.text || t.choices?.length ? (
                    <ReplyBody turn={t} busy={busy} spec={spec} onPick={onPick} onNext={t.id === lastId ? sendNext : undefined} />
                  ) : (
                    t.streaming && !t.activity.length && <div className="thinking">Thinking</div>
                  )}
                  {t.error && <div className="msg-error">{t.error}</div>}
                  {!t.streaming && t.changed && t.before && onRevert && (
                    <button
                      className="msg-revert"
                      onClick={() => onRevert(t.before!)}
                      disabled={busy || JSON.stringify(spec) === JSON.stringify(t.before)}
                      title="Put the design back to what it was before this reply"
                    >
                      <IconUndo width={14} height={14} /> Back to before this reply
                    </button>
                  )}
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
        {imageError && !off && (
          <div className="composer-about composer-error" role="status">
            <span>{imageError}</span>
            <button onClick={() => setImageError("")} aria-label="Dismiss" title="Dismiss">
              ×
            </button>
          </div>
        )}
        <div className={"composer" + (off ? " off" : "")}>
          {(images.length > 0 || preparing > 0) && (
            <div className="composer-images">
              {images.map((img, i) => (
                <div key={img.id} className="composer-image">
                  <img src={jpegUrl(img.thumb)} alt={`Reference image ${i + 1}`} onClick={() => setZoom(img.thumb)} />
                  <button
                    onClick={() => setImages((all) => all.filter((x) => x.id !== img.id))}
                    aria-label={`Remove reference image ${i + 1}`}
                    title="Remove"
                  >
                    ×
                  </button>
                </div>
              ))}
              {Array.from({ length: preparing }, (_, i) => (
                <div key={`p${i}`} className="composer-image loading" aria-label="Preparing image" />
              ))}
            </div>
          )}
          <div className="composer-row">
            <button
              className="attach"
              onClick={() => picker.current?.click()}
              disabled={off || images.length + preparing >= MAX_IMAGES}
              aria-label="Add a photo or sketch"
              title="Add a photo or sketch as a reference"
            >
              <IconImage width={19} height={19} />
            </button>
            <input
              ref={picker}
              type="file"
              accept="image/*"
              multiple
              hidden
              onChange={(e) => {
                void addImages(imageFiles(e.target.files));
                e.target.value = "";
              }}
            />
            <textarea
              ref={input}
              rows={1}
              value={draft}
              disabled={off}
              placeholder={
                off
                  ? status?.locked
                    ? "The chat needs an access code"
                    : "Chat is not available here"
                  : about
                    ? `Ask about the ${about.toLowerCase()}…`
                    : images.length
                      ? "What do you like about it?"
                      : panel
                        ? "Or say it in your own words…"
                        : turns.length
                        ? "Ask for a change…"
                        : "Describe what you want to build…"
              }
              onChange={(e) => setDraft(e.target.value)}
              onPaste={(e) => {
                const files = imageFiles(e.clipboardData.files);
                if (files.length) {
                  e.preventDefault();
                  void addImages(files);
                }
              }}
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
              <button className="send" onClick={submit} disabled={!canSend} aria-label="Send">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                  <path d="M12 19V5M6 11l6-6 6 6" />
                </svg>
              </button>
            )}
          </div>
        </div>
        <div className="composer-note">Every design is checked against the project's safety rules. Prices are indicative.</div>
      </div>
      {dragging && <div className="chat-drop">Drop a photo or sketch</div>}
      {zoom && (
        <div className="img-zoom" onClick={() => setZoom(null)} role="dialog" aria-label="Reference image">
          <img src={jpegUrl(zoom)} alt="Reference image" />
        </div>
      )}
    </section>
  );
}
