import { useEffect, useRef, useState } from "react";
import type { TurnRating } from "../assistant";
import { quality, type CriteriaDoc, type Criterion } from "../quality";
import { IconThumbDown, IconThumbUp } from "./icons";

export interface RatingValue {
  thumb: 1 | -1 | null;
  scores: Record<string, number>;
  comment: string;
}

/** One criterion's points as buttons, with what the ends of its scale mean. */
function PointsRow({
  c, value, onChange,
}: {
  c: Criterion;
  value: number | undefined;
  onChange: (points: number | undefined) => void;
}) {
  const points = Array.from({ length: c.scale }, (_, i) => i + 1);
  const yesNo = c.scale === 2;
  return (
    <div className="rate-row">
      <div className="rate-q">
        <span className="rate-name">{c.name}</span>
        <span className="rate-question">{c.question}</span>
      </div>
      <div className={"rate-points" + (yesNo ? " yesno" : "")} role="radiogroup" aria-label={c.name}>
        {points.map((p) => (
          <button
            key={p}
            type="button"
            role="radio"
            aria-checked={value === p}
            className={value === p ? "on" : ""}
            title={p === 1 ? c.low : p === c.scale ? c.high : undefined}
            onClick={() => onChange(value === p ? undefined : p)}
          >
            {yesNo ? (p === 1 ? "No" : "Yes") : p}
          </button>
        ))}
      </div>
      {!yesNo && (c.low || c.high) && (
        <div className="rate-ends">
          <span>{c.low}</span>
          <span>{c.high}</span>
        </div>
      )}
    </div>
  );
}

/** Points per criterion and a comment. Used under chat replies and on the Quality page. */
export function RatingForm({
  criteria, value, onChange, onSave, onCancel, saving, error, saveLabel = "Save rating",
}: {
  criteria: CriteriaDoc;
  value: RatingValue;
  onChange: (v: RatingValue) => void;
  onSave: () => void;
  onCancel?: () => void;
  saving: boolean;
  error: string;
  saveLabel?: string;
}) {
  return (
    <div className="rate-form">
      {criteria.criteria.map((c) => (
        <PointsRow
          key={c.id}
          c={c}
          value={value.scores[c.id]}
          onChange={(p) => {
            const scores = { ...value.scores };
            if (p === undefined) delete scores[c.id];
            else scores[c.id] = p;
            onChange({ ...value, scores });
          }}
        />
      ))}
      <textarea
        className="rate-comment"
        rows={2}
        maxLength={2000}
        placeholder="What would have made it better? (optional)"
        value={value.comment}
        onChange={(e) => onChange({ ...value, comment: e.target.value })}
        aria-label="Comment"
      />
      {error && <div className="rate-error">{error}</div>}
      <div className="rate-actions">
        {onCancel && (
          <button type="button" className="btn ghost small" onClick={onCancel}>
            Cancel
          </button>
        )}
        <button type="button" className="btn primary small" onClick={onSave} disabled={saving}>
          {saving ? "Saving…" : saveLabel}
        </button>
      </div>
    </div>
  );
}

/** Thumbs under a chat reply; "Rate in detail" opens the owner's criteria. */
export function RateBar({
  generationId, rating, onRated,
}: {
  generationId: string;
  rating?: TurnRating;
  onRated: (r: TurnRating) => void;
}) {
  const [criteria, setCriteria] = useState<CriteriaDoc | null>(null);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<RatingValue>({
    thumb: rating?.thumb ?? null, scores: rating?.scores ?? {}, comment: rating?.comment ?? "",
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (open && !criteria) quality.criteria().then(setCriteria, (e) => setError(e.message));
  }, [open, criteria]);
  // Bring the opened form into view: it opens under the last reply, often below the fold.
  useEffect(() => {
    if (open && criteria) box.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [open, criteria]);

  const save = async (value: RatingValue) => {
    setSaving(true);
    setError("");
    try {
      await quality.rate(generationId, value);
      onRated({ ...value, saved: true });
      setOpen(false);
    } catch (e) {
      setError((e as Error).message);
      onRated({ ...value, saved: false });
    } finally {
      setSaving(false);
    }
  };

  const thumb = (t: 1 | -1) => {
    const next = { ...draft, thumb: draft.thumb === t ? null : t };
    setDraft(next);
    save(next);
  };

  const detailed = rating?.saved && Object.keys(rating.scores).length > 0;
  return (
    <div className="ratebar" ref={box}>
      <div className="ratebar-line">
        <button
          type="button"
          className={"rate-thumb" + (draft.thumb === 1 ? " on" : "")}
          aria-pressed={draft.thumb === 1}
          aria-label="Good design"
          title="Good design"
          onClick={() => thumb(1)}
        >
          <IconThumbUp width={15} height={15} />
        </button>
        <button
          type="button"
          className={"rate-thumb" + (draft.thumb === -1 ? " on down" : "")}
          aria-pressed={draft.thumb === -1}
          aria-label="Not right"
          title="Not right"
          onClick={() => thumb(-1)}
        >
          <IconThumbDown width={15} height={15} />
        </button>
        {!open && (
          <button type="button" className="rate-more" onClick={() => setOpen(true)}>
            {detailed ? "Rated in detail · Edit" : rating?.saved ? "Thanks · Rate in detail" : "Rate in detail"}
          </button>
        )}
        {error && !open && <span className="rate-error inline">{error}</span>}
      </div>
      {open &&
        (criteria ? (
          <RatingForm
            criteria={criteria}
            value={draft}
            onChange={setDraft}
            onSave={() => save(draft)}
            onCancel={() => setOpen(false)}
            saving={saving}
            error={error}
          />
        ) : (
          <div className="rate-form muted">{error || "Loading the criteria…"}</div>
        ))}
    </div>
  );
}
