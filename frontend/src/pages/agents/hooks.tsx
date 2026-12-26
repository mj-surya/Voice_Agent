import { useQuery } from "@tanstack/react-query";
import { Loader2, Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ApiError, audioUrl, get } from "@/lib/api";
import type { AgentDetail, AgentSummary, AgentTemplate, KnowledgeBase } from "@/lib/types";

export type Options = { languages: { code: string; name: string }[]; model_tiers: { key: string; name: string; description: string }[]; engine_ready: boolean };

export const useAgents = () => useQuery({ queryKey: ["agents"], queryFn: () => get<AgentSummary[]>("/agents") });
export const useAgent = (id?: string) => useQuery({ queryKey: ["agent", id], queryFn: () => get<AgentDetail>(`/agents/${id}`), enabled: !!id });
export const useTemplates = () => useQuery({ queryKey: ["agent-templates"], queryFn: () => get<AgentTemplate[]>("/agents/templates"), staleTime: 300_000 });
export const useAgentOptions = () => useQuery({ queryKey: ["agent-options"], queryFn: () => get<Options>("/agents/options"), staleTime: 300_000 });
export const useKnowledgeBases = () => useQuery({ queryKey: ["knowledge-bases"], queryFn: () => get<KnowledgeBase[]>("/knowledge-bases") });

/** Single shared audio element so only one preview plays at a time. */
let current: { audio: HTMLAudioElement; url: string; stop: () => void } | null = null;

export function usePlayer() {
  const [state, setState] = useState<"idle" | "loading" | "playing">("idle");
  const mine = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => { if (current && current.audio === mine.current) current.stop(); }, []);
  const play = async (path: string, body?: unknown) => {
    if (state === "playing") { current?.stop(); return; }
    current?.stop();
    setState("loading");
    try {
      const url = await audioUrl(path, body);
      const audio = new Audio(url);
      mine.current = audio;
      const stop = () => { audio.pause(); URL.revokeObjectURL(url); setState("idle"); if (current?.audio === audio) current = null; };
      current = { audio, url, stop };
      audio.onended = stop;
      await audio.play();
      setState("playing");
    } catch (e) {
      setState("idle");
      toast.error(e instanceof ApiError ? e.message : "Couldn't play this preview.");
    }
  };
  return { state, play };
}

export function PlayButton({ path, body, label = "Preview", size = "sm" }: { path: string; body?: unknown; label?: string; size?: "sm" | "icon" }) {
  const { state, play } = usePlayer();
  const Icon = state === "loading" ? Loader2 : state === "playing" ? Pause : Play;
  return (
    <Button type="button" variant="secondary" size={size} onClick={(e) => { e.stopPropagation(); play(path, body); }} aria-label={label}>
      <Icon className={state === "loading" ? "animate-spin" : ""} />{size !== "icon" && (state === "playing" ? "Stop" : label)}
    </Button>
  );
}
