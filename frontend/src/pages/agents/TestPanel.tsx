import { Mic, MicOff, PhoneOff, Send, ThumbsDown, ThumbsUp } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, CardBody, CardHeader, Input } from "@/components/ui/primitives";
import { ApiError, post } from "@/lib/api";
import type { AgentDetail } from "@/lib/types";

type Msg = { from: "you" | "agent"; text: string };
type Session = { endSession: () => Promise<void>; getId: () => string; sendUserMessage?: (t: string) => void; setMicMuted?: (m: boolean) => void };

/**
 * Live browser test. The backend returns a short-lived signed connection URL; the browser talks to the voice engine
 * directly over it. No API keys are ever sent to the browser.
 */
export default function TestPanel({ agent, onEnded }: { agent: AgentDetail; onEnded?: () => void }) {
  const [mode, setMode] = useState<"voice" | "text">("voice");
  const [status, setStatus] = useState<"idle" | "connecting" | "connected" | "ended">("idle");
  const [speaking, setSpeaking] = useState(false);
  const [muted, setMuted] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [rated, setRated] = useState<"good" | "bad" | null>(null);
  const conv = useRef<Session | null>(null);
  const meta = useRef<{ sessionId: string; started: number; ref?: string } | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => () => { conv.current?.endSession().catch(() => undefined); }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ block: "nearest" }); }, [msgs]);

  const start = async () => {
    setError(null); setMsgs([]); setRated(null); setStatus("connecting");
    try {
      if (mode === "voice") {
        try { (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop()); }
        catch { throw new Error("Microphone access was blocked. Allow microphone access in your browser and try again."); }
      }
      const s = await post<{ session_id: string; connection_url: string }>(`/agents/${agent.id}/test-session`, { mode });
      meta.current = { sessionId: s.session_id, started: Date.now() };
      const { Conversation } = await import("@elevenlabs/client");
      const common = {
        signedUrl: s.connection_url,
        onConnect: ({ conversationId }: { conversationId: string }) => { setStatus("connected"); if (meta.current) meta.current.ref = conversationId; },
        onDisconnect: () => { setStatus("ended"); setSpeaking(false); onEnded?.(); },
        onError: () => setError("The test connection had a problem. Please try again."),
        onMessage: (m: { message: string; role?: string; source?: string }) =>
          setMsgs((x) => [...x, { from: (m.role ?? m.source) === "user" ? "you" : "agent", text: m.message }]),
        onModeChange: ({ mode: md }: { mode: string }) => setSpeaking(md === "speaking"),
      };
      conv.current = (mode === "text"
        ? await Conversation.startSession({ ...common, textOnly: true })
        : await Conversation.startSession({ ...common, textOnly: false })) as unknown as Session;
    } catch (e) {
      setStatus("idle");
      setError(e instanceof ApiError || e instanceof Error ? e.message : "Couldn't start the test.");
    }
  };

  const stop = async () => {
    await conv.current?.endSession().catch(() => undefined);
    conv.current = null;
    setStatus("ended");
    await save();
  };

  const save = async (rating?: "good" | "bad") => {
    if (!meta.current) return;
    try {
      await post(`/agents/${agent.id}/test-session/${meta.current.sessionId}/result`, {
        conversation_ref: meta.current.ref, duration_seconds: Math.round((Date.now() - meta.current.started) / 1000),
        messages: msgs.length, rating,
      });
      if (rating) { setRated(rating); toast.success("Thanks — feedback saved."); }
    } catch { /* non-critical */ }
  };

  const send = (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim() || !conv.current?.sendUserMessage) return;
    conv.current.sendUserMessage(text.trim());
    setMsgs((x) => [...x, { from: "you", text: text.trim() }]);
    setText("");
  };

  const live = status === "connected" || status === "connecting";
  return (
    <Card>
      <CardHeader title="Test your agent" description="Talk or chat with the agent right here in your browser. Test conversations use your voice minutes." />
      <CardBody className="space-y-4">
        {agent.sync_status !== "synced" && <Alert tone="warning">Your latest changes aren't published yet. Starting a test will publish them first.</Alert>}
        {error && <Alert tone="error">{error}</Alert>}
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg bg-slate-100 p-0.5" role="tablist">
            {(["voice", "text"] as const).map((m) => (
              <button key={m} role="tab" aria-selected={mode === m} disabled={live} onClick={() => setMode(m)}
                className={`rounded-md px-3 py-1.5 text-sm font-medium ${mode === m ? "bg-white shadow-sm text-slate-900" : "text-slate-500"}`}>{m === "voice" ? "Voice call" : "Text chat"}</button>
            ))}
          </div>
          {!live ? <Button onClick={start}>{mode === "voice" ? <Mic /> : <Send />}{status === "ended" ? "Start again" : "Start test"}</Button>
            : <>
              <Button variant="danger" onClick={stop} loading={status === "connecting"}><PhoneOff />End test</Button>
              {mode === "voice" && conv.current?.setMicMuted && <Button variant="secondary" onClick={() => { conv.current?.setMicMuted?.(!muted); setMuted(!muted); }}>{muted ? <MicOff /> : <Mic />}{muted ? "Unmute" : "Mute"}</Button>}
            </>}
          {status === "connected" && <Badge tone={speaking ? "brand" : "green"}>{speaking ? "Agent speaking…" : "Listening"}</Badge>}
        </div>
        <div className="h-72 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50 p-3" aria-live="polite">
          {msgs.length === 0 ? <p className="grid h-full place-items-center text-sm text-slate-400">{status === "connecting" ? "Connecting…" : "The conversation will appear here."}</p>
            : msgs.map((m, i) => (
              <div key={i} className={`mb-2 flex ${m.from === "you" ? "justify-end" : ""}`}>
                <p className={`max-w-[80%] rounded-2xl px-3 py-2 text-sm ${m.from === "you" ? "bg-brand-600 text-white" : "bg-white text-slate-800 ring-1 ring-slate-200"}`}>{m.text}</p>
              </div>
            ))}
          <div ref={bottom} />
        </div>
        {mode === "text" && status === "connected" && (
          <form onSubmit={send} className="flex gap-2">
            <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Type a message…" aria-label="Message" />
            <Button type="submit" disabled={!text.trim()}><Send />Send</Button>
          </form>
        )}
        {status === "ended" && meta.current && (
          <div className="flex items-center gap-2 text-sm text-slate-600">How did it go?
            <Button size="sm" variant={rated === "good" ? "primary" : "secondary"} onClick={() => save("good")}><ThumbsUp />Good</Button>
            <Button size="sm" variant={rated === "bad" ? "danger" : "secondary"} onClick={() => save("bad")}><ThumbsDown />Needs work</Button>
          </div>
        )}
      </CardBody>
    </Card>
  );
}
