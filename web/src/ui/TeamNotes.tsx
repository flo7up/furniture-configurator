import { useEffect, useRef } from "react";
import type { AgentInfo } from "../assistant";
import { AgentAvatar, FALLBACK_AGENT } from "./ChatPanel";
import { IconNote } from "./icons";

export interface TeamNote {
  key: string;
  agent: string;
  part: string;
  text: string;
}

/**
 * The design team's notes behind one button. The 3D view stays clear until the person asks for them; then they
 * are a short list, and the note under the pointer (or the one tapped) shows where on the piece it belongs.
 */
export function TeamNotes({
  notes, agents, open, active, onOpen, onActive,
}: {
  notes: TeamNote[];
  agents: Map<string, AgentInfo>;
  open: boolean;
  /** The note whose part is marked in the 3D view. */
  active: string | null;
  onOpen: (open: boolean) => void;
  onActive: (key: string | null) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onOpen(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open, onOpen]);
  if (!notes.length) return null;
  const label = `${notes.length} note${notes.length > 1 ? "s" : ""} from the team`;
  return (
    <div className="team-notes" ref={box}>
      <button className={"toggle notes-toggle" + (open ? " on" : "")} onClick={() => onOpen(!open)} aria-expanded={open} title={label}>
        <IconNote width={16} height={16} />
        <span className="notes-count">{notes.length}</span>
        <span className="notes-label">note{notes.length > 1 ? "s" : ""}</span>
      </button>
      {open && (
        <div className="team-notes-list" role="list" aria-label={label}>
          {notes.map((n) => {
            const a = agents.get(n.agent) ?? FALLBACK_AGENT;
            return (
              <button
                key={n.key}
                role="listitem"
                className={"team-note" + (n.key === active ? " active" : "")}
                style={{ ["--agent" as string]: a.color }}
                onMouseEnter={() => onActive(n.key)}
                onFocus={() => onActive(n.key)}
                onClick={() => onActive(n.key)}
              >
                <AgentAvatar agent={a} size={20} />
                <span>
                  <b>{a.name}</b> {n.text}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
