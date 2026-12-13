// Chat with the design assistant: /api/assistant (status) and /api/chat (one turn, server-sent events).
import { useCallback, useEffect, useRef, useState } from "react";
import type { Choice, ChoiceSet } from "./choices";
import type { ChatImage } from "./images";
import type { DesignSpec, RoomSettings } from "./types";

export interface AgentInfo {
  id: string;
  name: string;
  color: string;
  role: string;
}

export interface AssistantStatus {
  available: boolean;
  model: string | null;
  reason: string;
  agents: AgentInfo[];
  /** The server is set up, but this visitor needs the access code to chat (FC_ACCESS_SCOPE=chat). */
  locked?: boolean;
  /** Where to ask for an access code. */
  access_help?: string | null;
}

export interface PinnedNote {
  part: string;
  text: string;
}

export type ChatEvent =
  | { type: "start"; conversation_id: string; model: string }
  | { type: "text"; text: string }
  | { type: "rewind"; to: number }
  | { type: "activity"; agent: string; status: "working" | "done" | "error"; label: string }
  | { type: "design"; spec: DesignSpec; by: string; note: string }
  | { type: "view"; view: "3d" | "front" | "side" | "top"; exploded: boolean; opened?: boolean; highlight: string[]; step: number | null }
  | { type: "team"; agents: string[] }
  | { type: "review"; round: number; issues: string[]; fixed: boolean; explanation: string; changes?: Record<string, unknown> }
  | { type: "notes"; agent: string; summary: string; notes: PinnedNote[]; suggestions: string[] }
  | { type: "choices"; id: string; question: string; choices: Choice[] }
  | { type: "room"; room: RoomSettings }
  | { type: "error"; message: string }
  | { type: "generation"; id: string }
  | { type: "done" };

/** One line of the work log under a reply: the latest state of one agent's task. */
export interface Activity {
  agent: string;
  label: string;
  status: "working" | "done" | "error";
}

/** What this browser said about a reply: kept with the transcript so it survives a reload. */
export interface TurnRating {
  thumb: 1 | -1 | null;
  scores: Record<string, number>;
  comment: string;
  saved: boolean;
}

export interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  text: string;
  activity: Activity[];
  notes: number;
  fixes: number;
  error?: string;
  streaming?: boolean;
  /** The stored generation this reply can be rated as (only when the server records chats). */
  generationId?: string;
  /** The part selected in the 3D view when the person wrote this message. */
  about?: string;
  /** Previews (base64 JPEG) of the reference images the person attached to this message. */
  images?: string[];
  /** Choice cards the design team offered in this reply, where they stand in its text. */
  choices?: ChoiceSet[];
  rating?: TurnRating;
  /** The design as it was when the person sent the message this reply answers. */
  before?: DesignSpec;
  /** The design team changed the design in this reply. */
  changed?: boolean;
}

/** A chat as it is kept: with the draft in this browser, and with every saved design. */
export interface SavedChat {
  conversationId: string | null;
  turns: ChatTurn[];
}

const KEY = "fc.chat.v1";

function loadChat(): SavedChat {
  try {
    // the chat stays with the draft when the tab closes; before, it lived in the tab only
    const raw = localStorage.getItem(KEY) ?? sessionStorage.getItem(KEY);
    if (raw) {
      const data = JSON.parse(raw);
      const turns = (data.turns as ChatTurn[]).map((t) => ({ ...t, streaming: false }));
      return { conversationId: data.conversationId ?? null, turns };
    }
  } catch {
    /* a broken entry starts a fresh chat */
  }
  return { conversationId: null, turns: [] };
}

/**
 * A reply's text without its closing next steps. The design team ends a reply with lines that start with
 * ">> ": what the person might want next. The chat shows them as buttons, not as text.
 */
export function splitNext(text: string): { body: string; next: string[] } {
  const lines = text.replace(/\s+$/, "").split("\n");
  const next: string[] = [];
  while (lines.length) {
    const line = lines[lines.length - 1];
    const m = line.match(/^\s*>>\s*(.*?)\s*$/);
    if (m) {
      if (m[1]) next.unshift(m[1]);
    } else if (line.trim() && !/^\s*>\s*$/.test(line)) {
      break;
    }
    lines.pop();
  }
  return { body: lines.join("\n"), next: next.slice(0, 3) };
}

export async function fetchAssistantStatus(): Promise<AssistantStatus> {
  try {
    const r = await fetch("/api/assistant");
    if (r.ok) return r.json();
  } catch {
    /* handled below */
  }
  return { available: false, model: null, reason: "The design assistant is not reachable.", agents: [] };
}

/** Keep the transcript with the draft. Image previews go first when the browser's storage is full. */
function saveChat(conversationId: string | null, turns: ChatTurn[]) {
  const recent = turns.slice(-60);
  const attempts = [recent, recent.map((t, i) => (i < recent.length - 6 ? { ...t, images: undefined } : t)),
    recent.map((t) => ({ ...t, images: undefined })),
    recent.slice(-12).map((t) => ({ ...t, images: undefined, before: undefined }))];
  for (const kept of attempts) {
    try {
      localStorage.setItem(KEY, JSON.stringify({ conversationId, turns: kept }));
      return;
    } catch {
      /* quota: try again with less */
    }
  }
}

/** The chat as a saved design keeps it: the last turns, without image previews. */
export function chatForDesign(conversationId: string | null, turns: ChatTurn[]): SavedChat | undefined {
  const kept = turns.filter((t) => !t.streaming).slice(-40).map((t) => ({ ...t, images: undefined }));
  return kept.length ? { conversationId, turns: kept } : undefined;
}

interface ChatBody {
  conversation_id: string | null;
  message: string;
  spec: DesignSpec;
  part?: string;
  images?: { media_type: "image/jpeg"; data: string; thumb: string }[];
  /** Choice cards tapped since the last reply: "question: label". */
  picked?: string[];
  /** The room the 3D view shows the piece in, so the design team knows the person's room. */
  room?: RoomSettings;
}

/** POST one message and call `onEvent` for every server-sent event until the stream ends. */
async function streamChat(body: ChatBody, onEvent: (e: ChatEvent) => void, signal: AbortSignal): Promise<void> {
  const r = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if ((r.status === 413 || r.status === 422) && body.images?.length)
    throw new Error("The images could not be sent: they are too large. Try fewer or smaller images.");
  if (!r.ok || !r.body) throw new Error(`The assistant request failed (${r.status}).`);
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    let cut: number;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      const data = chunk
        .split("\n")
        .filter((l) => l.startsWith("data: "))
        .map((l) => l.slice(6))
        .join("\n");
      if (data) onEvent(JSON.parse(data) as ChatEvent);
    }
    if (done) return;
  }
}

const uid = () => Math.random().toString(36).slice(2, 10);

/**
 * The chat transcript and its connection to the server. Events that change the design or the 3D view
 * are handed to `onEvent`; text and activity are folded into the transcript here.
 */
export function useAssistant(
  getSpec: () => DesignSpec,
  onEvent: (e: ChatEvent) => void,
  getRoom: () => RoomSettings | null = () => null,
  /** False while nothing is designed yet: the first reply has no earlier design to go back to. */
  hasDesign: () => boolean = () => true,
) {
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const initial = useRef(loadChat());
  const [turns, setTurns] = useState<ChatTurn[]>(initial.current.turns);
  const conversation = useRef<string | null>(initial.current.conversationId);
  const [busy, setBusy] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const handler = useRef(onEvent);
  handler.current = onEvent;
  // cards tapped since the last message, by set: told to the design team with the next one
  const picks = useRef(new Map<string, string>());

  useEffect(() => {
    fetchAssistantStatus().then(setStatus);
  }, []);

  useEffect(() => {
    saveChat(conversation.current, turns);
  }, [turns]);

  const patchLast = useCallback((fn: (t: ChatTurn) => ChatTurn) => {
    setTurns((all) => (all.length ? [...all.slice(0, -1), fn(all[all.length - 1])] : all));
  }, []);

  const send = useCallback(
    async (message: string, part?: { id: string; name: string }, images: ChatImage[] = []) => {
      const text = message.trim();
      if ((!text && !images.length) || abort.current) return;
      const ctrl = new AbortController();
      abort.current = ctrl;
      setBusy(true);
      setTurns((all) => [
        ...all,
        {
          id: uid(), role: "user", text, activity: [], notes: 0, fixes: 0, about: part?.name,
          ...(images.length ? { images: images.map((i) => i.thumb) } : {}),
        },
        { id: uid(), role: "assistant", text: "", activity: [], notes: 0, fixes: 0, streaming: true, before: hasDesign() ? getSpec() : undefined },
      ]);
      const apply = (e: ChatEvent) => {
        switch (e.type) {
          case "start":
            conversation.current = e.conversation_id;
            break;
          case "text":
            patchLast((t) => ({ ...t, text: t.text + e.text }));
            break;
          case "rewind":
            patchLast((t) => ({
              ...t,
              text: t.text.slice(0, e.to),
              choices: t.choices?.map((c) => ({ ...c, at: Math.min(c.at, e.to) })),
            }));
            break;
          case "choices":
            patchLast((t) => ({
              ...t,
              choices: [...(t.choices ?? []), { id: e.id, question: e.question, choices: e.choices, at: t.text.length }],
            }));
            break;
          case "activity":
            patchLast((t) => {
              const others = t.activity.filter((a) => a.agent !== e.agent);
              const at = t.activity.findIndex((a) => a.agent === e.agent);
              const entry = { agent: e.agent, label: e.label, status: e.status };
              const activity = at < 0 ? [...others, entry] : t.activity.map((a, i) => (i === at ? entry : a));
              return { ...t, activity };
            });
            break;
          case "notes":
            patchLast((t) => ({ ...t, notes: t.notes + e.notes.length }));
            break;
          case "review":
            if (e.fixed || e.changes) patchLast((t) => ({ ...t, fixes: t.fixes + 1 }));
            break;
          case "error":
            patchLast((t) => ({ ...t, error: e.message }));
            break;
          case "generation":
            patchLast((t) => ({ ...t, generationId: e.id }));
            break;
          case "design":
            patchLast((t) => (t.changed ? t : { ...t, changed: true }));
            break;
        }
        handler.current(e);
      };
      const picked = [...picks.current.values()];
      picks.current.clear();
      try {
        await streamChat(
          {
            conversation_id: conversation.current, message: text, spec: getSpec(), part: part?.id,
            ...(picked.length ? { picked } : {}),
            ...(getRoom() ? { room: getRoom()! } : {}),
            ...(images.length
              ? { images: images.map((i) => ({ media_type: "image/jpeg" as const, data: i.data, thumb: i.thumb })) }
              : {}),
          },
          apply,
          ctrl.signal,
        );
      } catch (err) {
        if ((err as Error).name !== "AbortError") patchLast((t) => ({ ...t, error: String((err as Error).message ?? err) }));
      } finally {
        abort.current = null;
        setBusy(false);
        patchLast((t) => ({
          ...t,
          streaming: false,
          activity: t.activity.map((a) => (a.status === "working" ? { ...a, status: ctrl.signal.aborted ? "error" : "done" } : a)),
          text: t.text || (ctrl.signal.aborted ? "Stopped." : t.text),
        }));
      }
    },
    [getSpec, getRoom, hasDesign, patchLast],
  );

  const stop = useCallback(() => abort.current?.abort(), []);

  const reset = useCallback(() => {
    abort.current?.abort();
    conversation.current = null;
    picks.current.clear();
    setTurns([]);
  }, []);

  /** After a tap: the cards of a set whose change is in the design now. The next message tells the team. */
  const pick = useCallback((set: ChoiceSet, on: Choice[]) => {
    for (const k of [...picks.current.keys()]) if (k.startsWith(`${set.id}:`)) picks.current.delete(k);
    for (const c of on) picks.current.set(`${set.id}:${c.id}`, set.question ? `${set.question}: ${c.label}` : c.label);
  }, []);

  const rate = useCallback((turnId: string, rating: TurnRating) => {
    setTurns((all) => all.map((t) => (t.id === turnId ? { ...t, rating } : t)));
  }, []);

  /** The chat as a saved design keeps it. */
  const snapshot = useCallback(() => chatForDesign(conversation.current, turns), [turns]);
  /** Open the chat a saved design was made in; a design saved without one starts a fresh chat. */
  const restore = useCallback((chat: SavedChat | undefined) => {
    abort.current?.abort();
    picks.current.clear();
    conversation.current = chat?.conversationId ?? null;
    setTurns((chat?.turns ?? []).map((t) => ({ ...t, streaming: false })));
  }, []);

  return { status, turns, busy, send, stop, reset, rate, pick, snapshot, restore };
}
