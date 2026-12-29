export type User = {
  id: string; email: string; full_name: string; phone: string | null; is_super_admin: boolean;
  email_verified: boolean; created_at: string; deletion_requested_at: string | null;
};
export type Onboarding = { steps: string[]; completed_steps: string[]; dismissed: boolean; completed_at: string | null };
export type Workspace = {
  id: string; name: string; slug: string; industry: string | null; business_email: string | null;
  contact_number: string | null; country: string; timezone: string; website: string | null; description: string | null;
  status: string; is_demo: boolean; created_at: string; onboarding: Onboarding;
  role?: { key: string; name: string }; permissions?: string[];
  limits?: Record<string, number>; usage?: Record<string, number>;
};
export type Plan = {
  id: string; code: string; name: string; description: string | null; currency: string;
  monthly_price: string; yearly_price: string; included_minutes: number; included_ai_minutes: number;
  max_agents: number; max_numbers: number; max_users: number; max_concurrent_calls: number;
  overage_per_minute: string; extra_agent_price: string; trial_days: number; is_enterprise: boolean;
  features: string[]; version: number; is_active?: boolean; is_public?: boolean; sort_order?: number; subscribers?: number;
};
export type Subscription = {
  id: string; status: string; billing_cycle: string; plan: Plan; trial_ends_at: string | null;
  current_period_start: string | null; current_period_end: string | null; cancel_at_period_end: boolean;
  extra_agents: number; discount_percent: string;
};
export type Check = { key: string; label: string; status: "pass" | "warn" | "fail" | "manual"; message: string };
export type PhoneSystem = {
  id: string; display_name: string; region: string; status: string; status_message: string | null;
  checks: Check[]; number_count: number | null; last_checked_at: string | null; connected_at: string; managed_by_platform?: boolean;
};
export type Capability = { label: string; status: "implemented" | "awaiting_credentials" | "requires_activation" | "not_implemented"; note: string };
export type VoiceItem = {
    id: string; name: string; language: string | null; languages?: string[]; gender: string | null; accent: string | null; description: string | null;
  category: string; is_cloned: boolean; has_preview: boolean; is_available: boolean; is_usable?: boolean;
  unavailable_reason?: string | null; used_by_agents?: number; notice?: string;
};
export type AgentSettings = {
  personality: string; speaking_style: string; business_context: string; instructions: string;
  data_collection: { name: string; description: string }[]; model_tier: "fast" | "balanced" | "advanced"; temperature: number;
  max_duration_seconds: number; turn_timeout: number; silence_end_call_timeout: number; stability: number;
  similarity_boost: number; speed: number; end_call_phrases: string; transfer_number: string; fallback_message: string;
};
export type AgentSummary = {
  id: string; name: string; description: string | null; purpose: string | null; template_key: string | null; language: string;
  supported_languages: string[]; language_voices: Record<string, string>;
  status: "draft" | "active" | "inactive"; voice: VoiceItem | null; current_version: number;
  sync_status: "pending" | "synced" | "failed"; sync_error: string | null; last_synced_at: string | null;
  created_at: string; updated_at: string; knowledge_base_ids: string[];
};
export type AgentDetail = AgentSummary & {
  first_message: string | null; system_prompt: string | null; settings: AgentSettings; activation_problems: string[];
};
export type AgentTemplate = {
  key: string; name: string; icon: string; category: string; purpose: string; first_message: string;
  personality: string; speaking_style: string; system_prompt: string; data_collection: { name: string; description: string }[];
};
export type AgentVersion = { version: number; note: string | null; created_at: string; is_current: boolean; snapshot: Record<string, any> };
export type KnowledgeDoc = {
  id: string; knowledge_base_id: string; name: string; source_type: "file" | "url" | "text" | "faq"; source_url: string | null;
  file_name: string | null; size_bytes: number | null; status: "pending" | "processing" | "ready" | "failed";
  error_message: string | null; created_at: string; can_retry: boolean;
};
export type KnowledgeBase = {
  id: string; name: string; description: string | null; created_at: string; documents: KnowledgeDoc[];
  counts: Record<"ready" | "processing" | "pending" | "failed", number>; agents: { id: string; name: string }[];
};
export type PhoneNumberItem = {
  id: string; number: string; label: string | null; country: string; status: "active" | "inactive" | "pending";
  routing_status: "not_configured" | "ready" | "failed"; routing_error: string | null; last_synced_at: string | null;
  agent: { id: string; name: string; status: string } | null; direction: "inbound" | "outbound" | "both" | null;
  can_inbound: boolean; can_outbound: boolean; purchase_cost?: string | null; monthly_rental_cost?: string | null;
  cost_currency?: string | null; created_at: string;
};
export type TestCallSource = { id: string; number: string; label: string };
export type AvailableNumber = {
  number: string; label: string | null; region: string | null; country: string; number_type: string; voice: boolean;
  rental_price: string | number | null; one_time_price: string | number | null; currency: string | null;
};
export type ConversationRow = {
  id: string; agent: { id: string; name: string | null } | null; channel: "phone" | "browser"; direction: "inbound" | "outbound" | null;
  from_number: string | null; to_number: string | null; call_status: string | null; status: string; outcome: string | null;
  started_at: string | null; duration_seconds: number; is_demo: boolean; summary: string | null; sentiment: string | null;
  follow_up_required: boolean; purpose: string | null;
};
export type ConversationDetail = ConversationRow & {
  transcript: { role: "agent" | "user"; message: string; time: number | null }[]; collected_data: Record<string, unknown>;
  evaluation: Record<string, unknown>; intent: string | null; failure_reason: string | null; business_number: string | null; has_recording: boolean;
};
