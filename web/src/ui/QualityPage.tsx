// The owner's Quality page: how good the design assistant's work is, what people and Claude said about
// it, the criteria behind the scores, and the regression suite. Route: #/quality[/tab[/id]].
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { encodeHash } from "../storage";
import type { DesignSpec } from "../types";
import {
  ownerKey, quality, setOwnerKey, when,
  type CriteriaDoc, type Criterion, type EvalCase, type Generation, type GenerationItem, type Me, type Rating,
  type RunDetail, type RunsState, type Step, type Summary, type Wish,
} from "../quality";
import { RichText } from "./ChatPanel";
import { IconBack, IconThumbDown, IconThumbUp } from "./icons";
import { RatingForm, type RatingValue } from "./Rating";

type Tab = "overview" | "generations" | "criteria" | "runs";
const TABS: [Tab, string][] = [
  ["overview", "Overview"],
  ["generations", "Generations"],
  ["criteria", "Criteria"],
  ["runs", "Eval runs"],
];

// Validated pair (dataviz palette slots 1 and 2): adjacent CVD ΔE 26.6, normal ΔE 35.2. Orange sits below
// 3:1 on the surface, so both series always carry visible labels and a table view.
const PEOPLE = "#257de0";
const CLAUDE = "#f47230";

function route(): { tab: Tab; id: string | null } {
  const [, , tab, id] = location.hash.split("/");
  const known = TABS.some(([t]) => t === tab);
  return { tab: known ? (tab as Tab) : "overview", id: known ? id ?? null : null };
}

function go(tab: Tab, id?: string | null) {
  location.hash = `#/quality/${tab}${id ? `/${id}` : ""}`;
}

const fmt = (v: number | null | undefined, digits = 0) => (v === null || v === undefined ? "–" : v.toFixed(digits));
const signed = (v: number | null | undefined, digits = 1) =>
  v === null || v === undefined ? "" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v).toFixed(digits)}`;

function useLoad<T>(load: () => Promise<T>, deps: unknown[]): [T | null, string, () => void] {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setError("");
    load().then((d) => live && setData(d), (e) => live && setError((e as Error).message));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return [data, error, () => setTick((t) => t + 1)];
}

// -- page ------------------------------------------------------------------------------------------

export default function QualityPage() {
  const [where, setWhere] = useState(route);
  const [me, meError, reloadMe] = useLoad<Me>(() => quality.me(), []);
  const [criteria, , reloadCriteria] = useLoad<CriteriaDoc>(() => quality.criteria(true), []);

  useEffect(() => {
    const onHash = () => setWhere(route());
    addEventListener("hashchange", onHash);
    return () => removeEventListener("hashchange", onHash);
  }, []);

  let body: ReactNode;
  if (meError) body = <div className="q-card q-empty">{meError}</div>;
  else if (!me) body = <div className="q-card q-empty">Loading…</div>;
  else if (!me.owner) body = <KeyGate keyRequired={me.key_required} onKey={reloadMe} />;
  else if (!me.recording) {
    body = (
      <div className="q-card q-empty">
        Recording is switched off on this server (<code>FC_RECORD=0</code>), so there is nothing to rate yet.
      </div>
    );
  } else if (!criteria) body = <div className="q-card q-empty">Loading…</div>;
  else if (where.tab === "overview") body = <Overview criteria={criteria} />;
  else if (where.tab === "generations") body = <Generations criteria={criteria} selected={where.id} />;
  else if (where.tab === "criteria") body = <CriteriaEditor criteria={criteria} onSaved={reloadCriteria} />;
  else body = <Runs criteria={criteria} selected={where.id} />;

  return (
    <div className="quality">
      <header className="topbar">
        <a className="btn ghost q-back" href="#" aria-label="Back to the designer">
          <IconBack /> <span className="btn-label">Designer</span>
        </a>
        <div className="brand">
          <div className="brand-name">Quality</div>
        </div>
        {me?.owner && (
          <nav className="q-tabs" aria-label="Quality sections">
            {TABS.map(([t, label]) => (
              <button key={t} className={where.tab === t ? "active" : ""} onClick={() => go(t)}>
                {label}
              </button>
            ))}
          </nav>
        )}
      </header>
      <main className="q-main">{body}</main>
    </div>
  );
}

function KeyGate({ keyRequired, onKey }: { keyRequired: boolean; onKey: () => void }) {
  const [key, setKey] = useState(ownerKey());
  return (
    <div className="q-card q-gate">
      <h2>This page is for the owner</h2>
      <p>
        {keyRequired
          ? "Enter the owner key set in FC_OWNER_KEY on the server. It stays in this browser."
          : "Open it on the machine that runs the server, or set FC_OWNER_KEY on the server and enter that key here."}
      </p>
      <div className="q-gate-row">
        <input type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="Owner key" aria-label="Owner key" />
        <button
          className="btn primary"
          onClick={() => {
            setOwnerKey(key.trim());
            onKey();
          }}
        >
          Continue
        </button>
      </div>
    </div>
  );
}

// -- overview --------------------------------------------------------------------------------------

function Tile({ label, value, note, delta }: { label: string; value: string; note?: string; delta?: string }) {
  return (
    <div className="q-tile">
      <div className="q-tile-label">{label}</div>
      <div className="q-tile-value">{value}</div>
      {(delta || note) && (
        <div className="q-tile-note">
          {delta && <span className="q-delta">{delta}</span>} {note}
        </div>
      )}
    </div>
  );
}

function Overview({ criteria }: { criteria: CriteriaDoc }) {
  const [days, setDays] = useState(30);
  const [summary, error] = useLoad<Summary>(() => quality.summary(days), [days, criteria.version]);
  const prevLabel = `vs previous ${days} days`;
  const s = summary;
  return (
    <div className="q-stack">
      <div className="q-filters">
        <div className="seg small" role="group" aria-label="Period">
          {[7, 30, 90].map((d) => (
            <button key={d} className={days === d ? "active" : ""} onClick={() => setDays(d)}>
              {d} days
            </button>
          ))}
        </div>
        {s && <span className="q-muted">{when(s.from + "T12:00:00Z", false)} – {when(s.to + "T12:00:00Z", false)}</span>}
      </div>
      {error && <div className="q-card q-empty">{error}</div>}
      {s && (
        <div className={"q-stack" + (summary === null ? " q-dim" : "")}>
          <div className="q-tiles">
            <Tile
              label="Quality score, from people"
              value={fmt(s.current.people_score)}
              delta={s.current.people_score !== null && s.previous.people_score !== null
                ? signed(s.current.people_score - s.previous.people_score) : undefined}
              note={s.previous.people_score !== null ? prevLabel : "out of 100"}
            />
            <Tile
              label={`Good designs (score ${s.pass_score} or more)`}
              value={s.current.good_share === null ? "–" : `${s.current.good_share}%`}
              note={`of ${s.current.rated} rated`}
            />
            <Tile
              label="Thumbs up"
              value={s.current.thumbs_up_share === null ? "–" : `${s.current.thumbs_up_share}%`}
              note={`${s.current.thumbs_up} up · ${s.current.thumbs_down} down`}
            />
            <Tile
              label="Rated by people"
              value={`${s.current.rated} of ${s.current.generations}`}
              note={s.current.errors ? `${s.current.errors} replies ended in an error` : "chat replies"}
            />
          </div>
          <div className="q-card">
            <div className="q-card-head">
              <h2>Quality over time</h2>
              <span className="q-muted">Daily average score out of 100</span>
            </div>
            <TrendChart daily={s.daily} pass={s.pass_score} />
          </div>
          <div className="q-card">
            <div className="q-card-head">
              <h2>By criterion</h2>
              <span className="q-muted">Where people and Claude agree, and where they don't</span>
            </div>
            <CriteriaTable rows={s.criteria} pass={s.pass_score} />
          </div>
          <p className="q-foot">
            Points are scaled to 0–100 per criterion and weighted with the{" "}
            <a href="#/quality/criteria">criteria</a> (version {criteria.version}). People are ratings given in the chat;
            Claude is its automatic grade. The disagreement column is the average gap between the two on the same reply:
            a large gap means Claude's grade cannot stand in for people on that criterion yet.
          </p>
        </div>
      )}
      <Wishes />
    </div>
  );
}

function Wishes() {
  const [data, error] = useLoad<{ wishes: Wish[] }>(() => quality.wishes(), []);
  const rows = data?.wishes ?? [];
  return (
    <div className="q-card">
      <div className="q-card-head">
        <h2>Wishes the designer could only come close to</h2>
        <span className="q-muted">Ideas for what to add next</span>
      </div>
      {error ? (
        <p className="q-muted">{error}</p>
      ) : !data ? (
        <p className="q-muted">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="q-muted">
          None yet. When a request needs something the configurator does not have, the designer builds the closest
          design and notes the wish here.
        </p>
      ) : (
        <div className="q-table-wrap">
          <table className="q-table q-wishes">
            <thead>
              <tr>
                <th>Wish</th>
                <th>Built instead</th>
                <th>When</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((w, i) => (
                <tr key={w.generation_id + i}>
                  <td title={w.brief}>{w.wish}</td>
                  <td className="q-muted">{w.closest}</td>
                  <td>
                    <a className="q-link" href={`#/quality/generations/${w.generation_id}`}>
                      {when(w.created_at)}
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Legend() {
  return (
    <div className="q-legend" aria-hidden>
      <span><i style={{ background: PEOPLE }} /> People</span>
      <span><i style={{ background: CLAUDE }} /> Claude</span>
    </div>
  );
}

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width];
}

/** Daily people and Claude scores as two lines, the pass score as a dashed reference, a crosshair tooltip. */
function TrendChart({ daily, pass }: { daily: Summary["daily"]; pass: number }) {
  const [box, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const H = 230;
  const m = { l: 34, r: 92, t: 14, b: 26 };
  const n = daily.length;
  const x = (i: number) => m.l + (n <= 1 ? 0 : (i * (width - m.l - m.r)) / (n - 1));
  const y = (v: number) => m.t + ((100 - v) * (H - m.t - m.b)) / 100;
  const any = daily.some((d) => d.people !== null || d.claude !== null);
  const series = [
    { key: "people" as const, name: "People", color: PEOPLE },
    { key: "claude" as const, name: "Claude", color: CLAUDE },
  ];
  const path = (key: "people" | "claude") =>
    daily
      .map((d, i) => (d[key] === null ? null : `${x(i).toFixed(1)},${y(d[key]!).toFixed(1)}`))
      .filter(Boolean)
      .map((p, i) => (i ? "L" : "M") + p)
      .join("");
  const ends = series
    .map((s) => {
      let i = daily.length - 1;
      while (i >= 0 && daily[i][s.key] === null) i--;
      return i < 0 ? null : { ...s, i, v: daily[i][s.key]! };
    })
    .filter((e): e is NonNullable<typeof e> => e !== null);
  const endLabels = ends.length < 2 || Math.abs(y(ends[0].v) - y(ends[1].v)) >= 16;
  const onMove = (clientX: number) => {
    const rect = box.current?.getBoundingClientRect();
    if (!rect || n < 1) return;
    const px = clientX - rect.left;
    const i = Math.round(((px - m.l) / Math.max(1, width - m.l - m.r)) * (n - 1));
    setHover(Math.max(0, Math.min(n - 1, i)));
  };
  const h = hover !== null ? daily[hover] : null;
  return (
    <div className="q-chart">
      <div className="q-chart-tools">
        <Legend />
        <button className="btn ghost small" onClick={() => setTable(!table)} aria-pressed={table}>
          {table ? "Chart" : "Table"}
        </button>
      </div>
      {table ? (
        <table className="q-table compact">
          <thead>
            <tr><th>Day</th><th className="q-num">People</th><th className="q-num">Ratings</th><th className="q-num">Claude</th><th className="q-num">Grades</th><th className="q-num">Replies</th></tr>
          </thead>
          <tbody>
            {daily.filter((d) => d.generations).reverse().map((d) => (
              <tr key={d.date}>
                <td>{when(d.date + "T12:00:00Z", false)}</td>
                <td className="q-num">{fmt(d.people, 1)}</td>
                <td className="q-num">{d.people_n}</td>
                <td className="q-num">{fmt(d.claude, 1)}</td>
                <td className="q-num">{d.claude_n}</td>
                <td className="q-num">{d.generations}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div
          className="q-chart-box"
          ref={box}
          tabIndex={0}
          role="img"
          aria-label="Daily quality score from people and from Claude"
          onPointerMove={(e) => onMove(e.clientX)}
          onPointerLeave={() => setHover(null)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") setHover((v) => Math.min(n - 1, (v ?? -1) + 1));
            if (e.key === "ArrowLeft") setHover((v) => Math.max(0, (v ?? n) - 1));
          }}
          onBlur={() => setHover(null)}
        >
          <svg width={width} height={H}>
            {[0, 25, 50, 75, 100].map((v) => (
              <g key={v}>
                <line x1={m.l} x2={width - m.r} y1={y(v)} y2={y(v)} className="q-grid" />
                <text x={m.l - 8} y={y(v) + 4} className="q-tick" textAnchor="end">{v}</text>
              </g>
            ))}
            <line x1={m.l} x2={width - m.r} y1={y(pass)} y2={y(pass)} className="q-ref" />
            {[0, Math.floor((n - 1) / 2), n - 1].filter((v, i, a) => a.indexOf(v) === i && v >= 0).map((i) => (
              <text key={i} x={x(i)} y={H - 6} className="q-tick" textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"}>
                {when(daily[i].date + "T12:00:00Z", false)}
              </text>
            ))}
            {series.map((s) => (
              <g key={s.key}>
                <path d={path(s.key)} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                {daily.map((d, i) =>
                  d[s.key] === null ? null : (
                    <circle key={i} cx={x(i)} cy={y(d[s.key]!)} r={4} fill={s.color} stroke="var(--panel)" strokeWidth={2} />
                  ),
                )}
              </g>
            ))}
            <text x={m.l + 6} y={y(pass) - 6} className="q-ref-label">Good: {pass}</text>
            {endLabels &&
              ends.map((e) => (
                <text key={e.key} x={x(e.i) + 9} y={y(e.v) + 4} className="q-end-label">
                  {e.name} {e.v.toFixed(0)}
                </text>
              ))}
            {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={m.t} y2={H - m.b} className="q-crosshair" />}
          </svg>
          {!any && <div className="q-chart-empty">No ratings in this period yet. Rate replies in the chat, or grade them with Claude.</div>}
          {h && (
            <div className="q-tip" style={{ left: Math.min(x(hover!) + 12, width - 170), top: 8 }}>
              <div className="q-tip-head">{when(h.date + "T12:00:00Z", false)}</div>
              {series.map((s) => (
                <div key={s.key} className="q-tip-row">
                  <i style={{ background: s.color }} />
                  <b>{fmt(h[s.key], 1)}</b>
                  <span>{s.name} · {s.key === "people" ? h.people_n : h.claude_n} rated</span>
                </div>
              ))}
              <div className="q-tip-foot">{h.generations} replies</div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** One criterion's people and Claude averages on a 0–100 track, with the pass score marked. */
function Dumbbell({ people, claude, pass }: { people: number | null; claude: number | null; pass: number }) {
  const W = 170, H = 22, pad = 6;
  const x = (v: number) => pad + (v * (W - 2 * pad)) / 100;
  return (
    <svg width={W} height={H} aria-hidden className="q-dumbbell">
      <line x1={x(0)} x2={x(100)} y1={H / 2} y2={H / 2} className="q-grid" />
      <line x1={x(pass)} x2={x(pass)} y1={4} y2={H - 4} className="q-ref" />
      {people !== null && claude !== null && (
        <line x1={x(people)} x2={x(claude)} y1={H / 2} y2={H / 2} stroke="var(--line-2)" strokeWidth={3} />
      )}
      {claude !== null && <circle cx={x(claude)} cy={H / 2} r={5} fill={CLAUDE} stroke="var(--panel)" strokeWidth={2} />}
      {people !== null && <circle cx={x(people)} cy={H / 2} r={5} fill={PEOPLE} stroke="var(--panel)" strokeWidth={2} />}
    </svg>
  );
}

function CriteriaTable({ rows, pass }: { rows: Summary["criteria"]; pass: number }) {
  return (
    <div className="q-table-wrap">
      <Legend />
      <table className="q-table">
        <thead>
          <tr>
            <th>Criterion</th>
            <th className="q-num" title="Share of the overall score">Weight</th>
            <th className="q-num">People</th>
            <th className="q-num">Claude</th>
            <th>0 – 100</th>
            <th className="q-num">Change</th>
            <th className="q-num">Disagreement</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>
                <div className="q-strong">{r.name}</div>
              </td>
              <td className="q-num">{r.share.toFixed(0)}%</td>
              <td className="q-num" title={`${r.people_n} ratings`}>{fmt(r.people)}</td>
              <td className="q-num" title={`${r.claude_n} grades`}>{r.graded ? fmt(r.claude) : <span className="q-muted">not graded</span>}</td>
              <td><Dumbbell people={r.people} claude={r.claude} pass={pass} /></td>
              <td className="q-num">{r.change === null ? "–" : signed(r.change)}</td>
              <td className="q-num" title={`${r.pairs} replies rated by both`}>{fmt(r.disagreement)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// -- generations -----------------------------------------------------------------------------------

const VIEWS: [string, string][] = [
  ["attention", "Needs attention"],
  ["down", "Thumbs down"],
  ["unrated", "Not rated"],
  ["curated", "Examples & lessons"],
  ["all", "All"],
];

function ScorePair({ people, claude }: { people: number | null; claude: number | null }) {
  return (
    <span className="q-scores">
      <span className="q-score" title="Score from people">
        <i style={{ background: PEOPLE }} />
        {fmt(people)}
      </span>
      <span className="q-score" title="Score from Claude">
        <i style={{ background: CLAUDE }} />
        {fmt(claude)}
      </span>
    </span>
  );
}

function Generations({ criteria, selected }: { criteria: CriteriaDoc; selected: string | null }) {
  const [view, setView] = useState("attention");
  const [origin, setOrigin] = useState("chat");
  const [list, error, reload] = useLoad(() => quality.generations(view, origin), [view, origin, criteria.version]);
  return (
    <div className="q-split">
      <div className="q-list-col">
        <div className="q-filters">
          <select value={view} onChange={(e) => setView(e.target.value)} aria-label="Show">
            {VIEWS.map(([v, label]) => (
              <option key={v} value={v}>{label}</option>
            ))}
          </select>
          <div className="seg small" role="group" aria-label="Source">
            <button className={origin === "chat" ? "active" : ""} onClick={() => setOrigin("chat")}>Chat</button>
            <button className={origin === "eval" ? "active" : ""} onClick={() => setOrigin("eval")}>Eval runs</button>
          </div>
          {list && <span className="q-muted">{list.total}</span>}
        </div>
        {error && <div className="q-card q-empty">{error}</div>}
        {list && list.items.length === 0 && (
          <div className="q-card q-empty">
            {view === "attention"
              ? "Nothing rated yet. Replies show up here once someone rates them or Claude grades them; the worst come first."
              : "Nothing here."}
          </div>
        )}
        <ul className="q-list">
          {list?.items.map((g) => (
            <GenerationRow key={g.id} g={g} active={g.id === selected} />
          ))}
        </ul>
      </div>
      <div className="q-detail-col">
        {selected ? (
          <GenerationDetail key={selected} id={selected} criteria={criteria} onChanged={reload} />
        ) : (
          <div className="q-card q-empty">Pick a reply to see what the designer did, how it was rated, and to teach the designer from it.</div>
        )}
      </div>
    </div>
  );
}

function GenerationRow({ g, active }: { g: GenerationItem; active: boolean }) {
  return (
    <li>
      <a className={"q-row" + (active ? " active" : "")} href={`#/quality/generations/${g.id}`}>
        <div className="q-row-top">
          <ScorePair people={g.people_score} claude={g.claude_score} />
          {g.thumbs.up > 0 && <span className="q-thumb up"><IconThumbUp width={13} height={13} /> {g.thumbs.up}</span>}
          {g.thumbs.down > 0 && <span className="q-thumb down"><IconThumbDown width={13} height={13} /> {g.thumbs.down}</span>}
          {g.example && <span className="q-tag">Example</span>}
          {g.lesson && <span className="q-tag">Lesson</span>}
          {g.error && <span className="q-tag warn">Error</span>}
          {g.image_count > 0 && (
            <span className="q-tag">
              {g.image_count} image{g.image_count > 1 ? "s" : ""}
            </span>
          )}
          <span className="q-row-date">{when(g.created_at)}</span>
        </div>
        <div className="q-row-brief">{g.brief}</div>
        <div className="q-row-meta">
          {g.case_id ? `Case ${g.case_id} · ` : ""}
          {g.title ?? "No design"}
          {g.price ? ` · CHF ${g.price.toFixed(0)}` : ""}
          {g.buildable === false ? " · a check fails" : ""}
          {g.comments.length ? ` · “${g.comments[0].slice(0, 60)}${g.comments[0].length > 60 ? "…" : ""}”` : ""}
        </div>
      </a>
    </li>
  );
}

function stepText(s: Step): { who: string; text: string; bad: boolean } {
  if (s.kind === "tool") {
    const input = Object.entries(s.input ?? {})
      .filter(([k, v]) => v !== null && v !== "" && k !== "note")
      .map(([k, v]) => `${k.replace(/_mm$/, "")} ${typeof v === "object" ? JSON.stringify(v) : v}`)
      .join(", ");
    let text = `${s.tool}${input ? ` (${input})` : ""}`;
    if (s.error) text += ` — ${s.error}`;
    else if (s.failed_checks?.length) text += ` — fails: ${s.failed_checks.join(", ")}`;
    return { who: "Designer", text, bad: !s.ok || !!s.failed_checks?.length };
  }
  if (s.kind === "review") {
    return { who: "Reviewer", text: `Round ${s.round}: ${s.issues?.join(", ")}. ${s.explanation ?? ""}`, bad: !s.fixed };
  }
  if (s.kind === "advice") {
    const more = s.suggestions?.length ? ` Suggests: ${s.suggestions.join(" / ")}` : "";
    return { who: s.agent ?? "Specialist", text: `${s.summary ?? ""}${more}`, bad: false };
  }
  return { who: s.agent ?? "Team", text: s.label ?? "Skipped", bad: true };
}

function RatingCard({ r, criteria }: { r: Rating; criteria: CriteriaDoc }) {
  const names = new Map(criteria.criteria.map((c) => [c.id, c.name]));
  const who = r.source === "claude" ? `Claude (${r.rater})` : r.owner ? "You" : "A person in the chat";
  return (
    <div className="q-rating">
      <div className="q-rating-head">
        <span className="q-strong">{who}</span>
        {r.thumb === 1 && <span className="q-thumb up"><IconThumbUp width={13} height={13} /></span>}
        {r.thumb === -1 && <span className="q-thumb down"><IconThumbDown width={13} height={13} /></span>}
        {r.score !== null && <span className="q-pill">{r.score.toFixed(0)}</span>}
        <span className="q-muted">{when(r.updated_at)}</span>
      </div>
      {Object.keys(r.scores).length > 0 && (
        <ul className="q-points">
          {Object.entries(r.scores).map(([cid, s]) => (
            <li key={cid}>
              <span className="q-points-name">{names.get(cid) ?? cid}</span>
              <span className="q-points-bar" aria-hidden>
                <span style={{ width: `${((s.points - 1) / Math.max(1, s.of - 1)) * 100}%` }} />
              </span>
              <span className="q-points-val">{s.points}/{s.of}</span>
              {r.reasons[cid] && <span className="q-points-reason">{r.reasons[cid]}</span>}
            </li>
          ))}
        </ul>
      )}
      {r.comment && <p className="q-comment">{r.comment}</p>}
    </div>
  );
}

function GenerationDetail({ id, criteria, onChanged }: { id: string; criteria: CriteriaDoc; onChanged: () => void }) {
  const [gen, error, reload] = useLoad<Generation>(() => quality.generation(id), [id]);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [mine, setMine] = useState<RatingValue | null>(null);
  const [lesson, setLesson] = useState<string | null>(null);

  const refresh = useCallback(() => {
    reload();
    onChanged();
  }, [reload, onChanged]);

  const act = async (label: string, fn: () => Promise<unknown>, done: string) => {
    setBusy(label);
    setNote("");
    try {
      await fn();
      setNote(done);
      refresh();
    } catch (e) {
      setNote((e as Error).message);
    } finally {
      setBusy("");
    }
  };

  if (error) return <div className="q-card q-empty">{error}</div>;
  if (!gen) return <div className="q-card q-empty">Loading…</div>;
  const own = gen.ratings.find((r) => r.source === "people" && r.owner);
  const value: RatingValue = mine ?? {
    thumb: own?.thumb ?? null,
    scores: Object.fromEntries(Object.entries(own?.scores ?? {}).map(([k, v]) => [k, v.points])),
    comment: own?.comment ?? "",
  };
  const d = gen.design;
  const dims = d?.dimensions_mm ?? {};
  const size = ["length", "width", "height"]
    .map((k) => dims[k as keyof typeof dims])
    .filter(Boolean)
    .map((v) => (v! / 10).toFixed(0))
    .join(" × ");
  const spec = gen.final_spec as DesignSpec | null;
  const tokens = (gen.usage.input_tokens ?? 0) + (gen.usage.output_tokens ?? 0);

  return (
    <div className="q-card q-detail">
      <div className="q-detail-meta">
        {when(gen.created_at)} · {gen.origin === "eval" ? `eval case ${gen.case_id}` : `chat, message ${gen.turn}`} ·{" "}
        {(gen.duration_ms / 1000).toFixed(0)} s · {tokens.toLocaleString()} tokens · {gen.model}
      </div>
      {gen.earlier.length > 0 && (
        <details className="q-earlier">
          <summary>{gen.earlier.length} earlier message{gen.earlier.length > 1 ? "s" : ""} in this chat</summary>
          <ol>{gen.earlier.map((m, i) => <li key={i}>{m}</li>)}</ol>
        </details>
      )}
      {gen.images?.length > 0 && (
        <div className="q-images" aria-label="Reference images">
          {gen.images.map((img, i) => (
            <img key={i} src={`data:${img.media_type};base64,${img.data}`} alt={`Reference image ${i + 1}`} />
          ))}
        </div>
      )}
      <blockquote className="q-brief">{gen.brief}</blockquote>
      {gen.error && <div className="msg-error">{gen.error}</div>}
      {gen.reply && (
        <div className="q-reply">
          <RichText text={gen.reply} />
        </div>
      )}

      {d && (
        <section className="q-section">
          <h3>Design</h3>
          <div className="q-design">
            <div>
              <div className="q-strong">{d.title}</div>
              <div className="q-muted">
                {size} cm · {d.spec.tier} level{d.price ? ` · CHF ${d.price.total.toFixed(0)}` : ""}
              </div>
              <div className={d.buildable ? "q-ok" : "q-bad"}>
                {d.buildable ? `Passes all ${d.checks.passed} checks` : `Fails: ${d.checks.failed.map((c) => c.title).join(", ")}`}
              </div>
            </div>
            {spec?.option && (
              <a className="btn small" href={"/" + encodeHash(spec, d.title ?? "")}>
                Open in designer
              </a>
            )}
          </div>
        </section>
      )}

      {gen.steps.length > 0 && (
        <section className="q-section">
          <h3>What the team did</h3>
          <ol className="q-steps">
            {gen.steps.map((s, i) => {
              const t = stepText(s);
              return (
                <li key={i} className={t.bad ? "bad" : ""}>
                  <span className="q-step-who">{t.who}</span> {t.text}
                </li>
              );
            })}
          </ol>
        </section>
      )}

      <section className="q-section">
        <h3>Ratings</h3>
        {gen.ratings.length === 0 && <p className="q-muted">Not rated yet.</p>}
        {gen.ratings.map((r) => (
          <RatingCard key={r.id} r={r} criteria={criteria} />
        ))}
        <div className="q-actions">
          <button
            className="btn small"
            disabled={!!busy}
            title="Sends this reply to Claude with your criteria. Uses API credits."
            onClick={() => act("grade", () => quality.grade(gen.id), "Graded by Claude.")}
          >
            {busy === "grade" ? "Grading…" : "Grade with Claude"}
          </button>
        </div>
      </section>

      <section className="q-section">
        <h3>Your rating</h3>
        <div className="q-thumbs">
          {([1, -1] as const).map((t) => (
            <button
              key={t}
              className={"rate-thumb" + (value.thumb === t ? (t === 1 ? " on" : " on down") : "")}
              aria-pressed={value.thumb === t}
              aria-label={t === 1 ? "Good design" : "Not right"}
              onClick={() => setMine({ ...value, thumb: value.thumb === t ? null : t })}
            >
              {t === 1 ? <IconThumbUp width={15} height={15} /> : <IconThumbDown width={15} height={15} />}
            </button>
          ))}
        </div>
        <RatingForm
          criteria={criteria}
          value={value}
          onChange={setMine}
          saving={busy === "rate"}
          error=""
          saveLabel={own ? "Update your rating" : "Save your rating"}
          onSave={() => act("rate", () => quality.rate(gen.id, value), "Your rating is saved.")}
        />
      </section>

      <section className="q-section">
        <h3>Teach the designer</h3>
        <p className="q-muted">
          Examples and lessons go into the designer's instructions for every new chat. They change the prompt, so run
          the eval suite afterwards to see their effect.
        </p>
        <label className="q-check">
          <input
            type="checkbox"
            checked={gen.example}
            disabled={!!busy}
            onChange={(e) => act("example", () => quality.curate(gen.id, { example: e.target.checked }),
              e.target.checked ? "Now an example for the designer." : "No longer an example.")}
          />
          Use as an example of a good design
        </label>
        <textarea
          className="q-lesson"
          rows={2}
          maxLength={600}
          placeholder="A lesson in one sentence, e.g. “For adults, desks are size mark 7 unless they say otherwise.”"
          value={lesson ?? gen.lesson}
          onChange={(e) => setLesson(e.target.value)}
        />
        <div className="q-actions">
          <button
            className="btn small"
            disabled={!!busy || lesson === null || lesson === gen.lesson}
            onClick={() => act("lesson", () => quality.curate(gen.id, { lesson: lesson ?? "" }), "Lesson saved.")}
          >
            Save lesson
          </button>
          <button
            className="btn small"
            disabled={!!busy}
            title="Adds this request to evals/cases.yaml, with what the design should be"
            onClick={() => act("case", () => quality.addCase(gen.id), "Added to the eval suite (evals/cases.yaml).")}
          >
            Add to eval suite
          </button>
        </div>
      </section>
      {note && <div className="q-note" role="status">{note}</div>}
    </div>
  );
}

// -- criteria --------------------------------------------------------------------------------------

const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) || "criterion";

function CriteriaEditor({ criteria, onSaved }: { criteria: CriteriaDoc; onSaved: () => void }) {
  const [draft, setDraft] = useState<CriteriaDoc>(criteria);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const fresh = useRef(new Set<string>());
  useEffect(() => setDraft(criteria), [criteria]);
  const dirty = JSON.stringify(draft) !== JSON.stringify(criteria);
  const total = draft.criteria.reduce((a, c) => a + (Number(c.weight) || 0), 0);
  const patch = (i: number, p: Partial<Criterion>) =>
    setDraft({ ...draft, criteria: draft.criteria.map((c, j) => (j === i ? { ...c, ...p } : c)) });
  const move = (i: number, by: number) => {
    const list = [...draft.criteria];
    const [c] = list.splice(i, 1);
    list.splice(i + by, 0, c);
    setDraft({ ...draft, criteria: list });
  };
  const add = () => {
    const taken = new Set(draft.criteria.map((c) => c.id));
    let id = "new-criterion", n = 2;
    while (taken.has(id)) id = `new-criterion-${n++}`;
    fresh.current.add(id);
    setDraft({
      ...draft,
      criteria: [...draft.criteria, { id, name: "", question: "", scale: 5, low: "", high: "", weight: 1, graded: true }],
    });
  };
  const save = async () => {
    setSaving(true);
    setMessage("");
    try {
      const { shares: _shares, ...doc } = draft;
      void _shares;
      const saved = await quality.saveCriteria(doc);
      fresh.current.clear();
      setMessage(`Saved as version ${saved.version}.`);
      onSaved();
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="q-stack q-criteria">
      <div className="q-card">
        <div className="q-card-head">
          <h2>What a good generation is</h2>
          <span className="q-muted">Version {criteria.version} · evals/criteria.yaml</span>
        </div>
        <p className="q-muted">
          People rate each reply on these questions in the chat, and Claude grades the ones marked for it. Each
          criterion's points are scaled to 0–100; the weights decide how much each counts in the overall score.
          Older ratings keep the scale they were given on, so changing a scale or weight re-scores history
          consistently.
        </p>
        <label className="q-inline">
          A design counts as good at a score of
          <input
            type="number"
            min={0}
            max={100}
            value={draft.pass_score}
            onChange={(e) => setDraft({ ...draft, pass_score: Number(e.target.value) })}
          />
          or more
        </label>
      </div>
      {draft.criteria.map((c, i) => (
        <div className="q-card q-crit" key={c.id}>
          <div className="q-crit-head">
            <input
              className="q-crit-name"
              value={c.name}
              placeholder="Name, e.g. Fits the brief"
              maxLength={60}
              onChange={(e) => {
                const name = e.target.value;
                const p: Partial<Criterion> = { name };
                if (fresh.current.has(c.id)) {
                  const taken = new Set(draft.criteria.filter((_, j) => j !== i).map((x) => x.id));
                  let id = slug(name), n = 2;
                  while (taken.has(id)) id = `${slug(name)}-${n++}`;
                  fresh.current.delete(c.id);
                  fresh.current.add(id);
                  p.id = id;
                }
                patch(i, p);
              }}
              aria-label="Criterion name"
            />
            <span className="q-share" title="Share of the overall score">
              {total > 0 ? `${((100 * (Number(c.weight) || 0)) / total).toFixed(0)}%` : "–"}
            </span>
            <div className="q-crit-tools">
              <button className="btn ghost small" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up">↑</button>
              <button className="btn ghost small" disabled={i === draft.criteria.length - 1} onClick={() => move(i, 1)} aria-label="Move down">↓</button>
              <button
                className="btn ghost small"
                disabled={draft.criteria.length <= 1}
                onClick={() => setDraft({ ...draft, criteria: draft.criteria.filter((_, j) => j !== i) })}
              >
                Remove
              </button>
            </div>
          </div>
          <label className="q-field">
            <span>Question the rater answers</span>
            <textarea rows={2} maxLength={300} value={c.question} onChange={(e) => patch(i, { question: e.target.value })} />
          </label>
          <div className="q-crit-grid">
            <label className="q-field">
              <span>Scale</span>
              <select value={c.scale} onChange={(e) => patch(i, { scale: Number(e.target.value) })}>
                <option value={2}>No / yes</option>
                {[3, 4, 5, 6, 7, 10].map((s) => (
                  <option key={s} value={s}>1 to {s}</option>
                ))}
              </select>
            </label>
            <label className="q-field">
              <span>Weight</span>
              <input type="number" min={0.5} max={10} step={0.5} value={c.weight} onChange={(e) => patch(i, { weight: Number(e.target.value) })} />
            </label>
            <label className="q-field">
              <span>{c.scale === 2 ? "No means" : "1 means"}</span>
              <textarea rows={2} value={c.low} maxLength={200} onChange={(e) => patch(i, { low: e.target.value })} />
            </label>
            <label className="q-field">
              <span>{c.scale === 2 ? "Yes means" : `${c.scale} means`}</span>
              <textarea rows={2} value={c.high} maxLength={200} onChange={(e) => patch(i, { high: e.target.value })} />
            </label>
          </div>
          <label className="q-check">
            <input type="checkbox" checked={c.graded} onChange={(e) => patch(i, { graded: e.target.checked })} />
            Claude grades this too
          </label>
          <code className="q-id">{c.id}</code>
        </div>
      ))}
      <div>
        <button className="btn" onClick={add} disabled={draft.criteria.length >= 12}>
          Add criterion
        </button>
      </div>
      {(dirty || message) && (
        <div className="q-savebar" role="status">
          <span>{message || "Unsaved changes"}</span>
          {dirty && (
            <>
              <button className="btn ghost small" onClick={() => { setDraft(criteria); setMessage(""); }}>
                Discard
              </button>
              <button className="btn primary small" onClick={save} disabled={saving}>
                {saving ? "Saving…" : `Save as version ${criteria.version + 1}`}
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

// -- eval runs -------------------------------------------------------------------------------------

function Runs({ criteria, selected }: { criteria: CriteriaDoc; selected: string | null }) {
  const [state, error, reload] = useLoad<RunsState>(() => quality.runs(), []);
  const [cases] = useLoad<{ cases: EvalCase[] }>(() => quality.cases(), []);
  const [confirm, setConfirm] = useState(false);
  const [grade, setGrade] = useState(true);
  const [note, setNote] = useState("");
  const [message, setMessage] = useState("");
  const running = state?.running ?? null;
  const [live, , reloadLive] = useLoad<RunDetail | null>(
    () => (running ? quality.run(running) : Promise.resolve(null)), [running]);

  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => {
      reload();
      reloadLive();
    }, 2000);
    return () => clearInterval(t);
  }, [running, reload, reloadLive]);

  const start = async () => {
    setMessage("");
    try {
      const r = await quality.startRun({ grade, note });
      setConfirm(false);
      setNote("");
      reload();
      go("runs", r.id);
    } catch (e) {
      setMessage((e as Error).message);
    }
  };

  const shown = selected ?? state?.runs.find((r) => r.status === "done")?.id ?? null;
  return (
    <div className="q-stack">
      <div className="q-card">
        <div className="q-card-head">
          <h2>Regression suite</h2>
          <span className="q-muted">{cases ? `${cases.cases.length} briefs in evals/cases.yaml` : ""}</span>
        </div>
        <p className="q-muted">
          A run sends each brief to the designer, checks what it built against the case's expectations, and has
          Claude grade the result with your criteria. A case passes when every expectation holds and the grade
          reaches {criteria.pass_score}. Run it after changing prompts, tools, examples or lessons, and compare with
          the run before.
        </p>
        {state && (
          <div className="q-status">
            <span>
              Prompts and tools <code>{state.prompt_version}</code>
            </span>
            {state.last_run === null ? (
              <span className="q-tag">No run yet</span>
            ) : state.changed ? (
              <span className="q-tag warn">Changed since the last run</span>
            ) : (
              <span className="q-tag ok">Same as the last run</span>
            )}
          </div>
        )}
        {running ? (
          <div className="q-running">
            <span className="q-spinner" aria-hidden />
            Running: {live?.results.length ?? 0} of {live?.cases ?? "…"} cases done
            <button className="btn small" onClick={() => quality.stopRun(running).then(reload, (e) => setMessage(e.message))}>
              Stop
            </button>
          </div>
        ) : confirm ? (
          <div className="q-confirm">
            <label className="q-check">
              <input type="checkbox" checked={grade} onChange={(e) => setGrade(e.target.checked)} />
              Grade each result with Claude
            </label>
            <input
              className="q-note-input"
              value={note}
              maxLength={300}
              placeholder="Note, e.g. what you changed"
              onChange={(e) => setNote(e.target.value)}
            />
            <div className="q-actions">
              <button className="btn ghost small" onClick={() => setConfirm(false)}>Cancel</button>
              <button className="btn primary small" onClick={start}>
                Run {cases?.cases.length ?? ""} briefs (uses API credits)
              </button>
            </div>
          </div>
        ) : (
          <div className="q-actions">
            <button className="btn primary" onClick={() => setConfirm(true)}>Run suite</button>
          </div>
        )}
        {message && <div className="rate-error">{message}</div>}
      </div>
      {error && <div className="q-card q-empty">{error}</div>}
      {state && state.runs.length > 0 && (
        <div className="q-card">
          <div className="q-card-head">
            <h2>Runs</h2>
          </div>
          <table className="q-table">
            <thead>
              <tr>
                <th>When</th>
                <th>Note</th>
                <th>Prompts</th>
                <th className="q-num">Passed</th>
                <th className="q-num">Score</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {state.runs.map((r) => (
                <tr key={r.id} className={"q-click" + (r.id === shown ? " active" : "")} onClick={() => go("runs", r.id)}>
                  <td>{when(r.created_at)}</td>
                  <td>{r.note}</td>
                  <td><code>{r.fingerprint}</code></td>
                  <td className="q-num">{r.summary.passed ?? "–"} / {r.cases}</td>
                  <td className="q-num">{fmt(r.summary.score, 1)}</td>
                  <td>{r.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {shown && <RunView id={shown} key={shown + (running ?? "")} live={shown === running ? live : undefined} />}
      {cases && (
        <details className="q-card q-cases">
          <summary>The briefs ({cases.cases.length})</summary>
          <ul>
            {cases.cases.map((c) => (
              <li key={c.id}>
                <code>{c.id}</code> {c.brief}
                <div className="q-muted">expects {JSON.stringify(c.expect ?? {})}{c.start ? ` · starts from ${JSON.stringify(c.start)}` : ""}</div>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function RunView({ id, live }: { id: string; live?: RunDetail | null }) {
  const [loaded, error] = useLoad<RunDetail | null>(() => (live ? Promise.resolve(null) : quality.run(id)), [id, !!live]);
  const run = live ?? loaded;
  const inProgress = run?.status === "running";
  // An unfinished run is not compared: its deltas would count the cases still to come as lost.
  const c = inProgress ? undefined : run?.comparison;
  const results = useMemo(
    () => [...(run?.results ?? [])].sort((a, b) => Number(a.passed) - Number(b.passed) || (a.score ?? 101) - (b.score ?? 101)),
    [run],
  );
  if (error) return <div className="q-card q-empty">{error}</div>;
  if (!run) return null;
  const s = run.summary;
  return (
    <div className="q-card">
      <div className="q-card-head">
        <h2>Run of {when(run.created_at)}</h2>
        <span className="q-muted">{run.model}{run.grader_model ? ` · graded by ${run.grader_model}` : ""}</span>
      </div>
      <div className="q-tiles small">
        <Tile label="Passed" value={inProgress ? `${run.results.filter((r) => r.passed).length} so far` : `${s.passed ?? 0} of ${s.cases ?? run.cases}`}
          delta={c?.previous ? signed(c.passed_change ?? 0, 0) : undefined} note={c?.previous ? "vs the run before" : ""} />
        <Tile label="Score" value={fmt(s.score, 1)} delta={c?.score_change !== undefined && c?.score_change !== null ? signed(c.score_change) : undefined}
          note={c?.previous ? (c.same_fingerprint ? "same prompts" : "prompts changed") : ""} />
        <Tile label="Expectations met" value={s.expectations_met === null || s.expectations_met === undefined ? "–" : `${s.expectations_met}%`} />
        <Tile label="Tokens" value={((s.tokens?.input_tokens ?? 0) + (s.tokens?.output_tokens ?? 0)).toLocaleString()}
          note={`${s.errors ?? 0} errors`} />
      </div>
      {c?.newly_failing?.length ? <p className="q-bad">Newly failing: {c.newly_failing.join(", ")}</p> : null}
      {c?.newly_passing?.length ? <p className="q-ok">Newly passing: {c.newly_passing.join(", ")}</p> : null}
      <ul className="q-results">
        {results.map((r) => (
          <li key={r.case_id} className={r.passed ? "pass" : "fail"}>
            <div className="q-result-head">
              <span className={"q-tag " + (r.passed ? "ok" : "warn")}>{r.passed ? "Pass" : "Fail"}</span>
              <code>{r.case_id}</code>
              <span className="q-pill">{fmt(r.score)}</span>
              {c?.case_changes?.[r.case_id] ? <span className="q-delta">{signed(c.case_changes[r.case_id])}</span> : null}
              {r.generation_id && (
                <a className="q-link" href={`#/quality/generations/${r.generation_id}`}>Open</a>
              )}
            </div>
            {r.brief && <div className="q-muted">{r.brief}</div>}
            {r.expectations.filter((x) => !x.ok).map((x) => (
              <div key={x.name} className="q-bad small">{x.name}: {x.detail}</div>
            ))}
            {r.error && <div className="q-bad small">{r.error}</div>}
          </li>
        ))}
      </ul>
    </div>
  );
}
