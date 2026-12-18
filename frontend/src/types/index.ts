export type Role = "user" | "assistant";

export interface ChatMessage {
  id: string;
  role: Role;
  content: string;
  created_at: string;
}

export interface Conversation {
  id: string;
  session_id: string;
  connection_id?: string | null;
  active_database?: string | null;
  title?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatQueryRequest {
  message: string;
  conversation_id?: string | null;
  session_id?: string | null;
  connection_id?: string | null;
  active_database?: string | null;
}

export interface ChatQueryResponse {
  conversation_id: string;
  session_id: string;
  message: string;
  operation_status?: string | null;
  confirmation_required: boolean;
  confirmation_action?: string | null;
  confirmation_target?: string | null;
  confirmation_token?: string | null;
  confirmation_expires_in?: number | null;
  active_database?: string | null;
  data?: unknown;
}

export interface ChatConfirmRequest {
  token: string;
}

export interface ChatConfirmResponse {
  ok: boolean;
  message: string;
  operation_status?: string | null;
  conversation_id?: string | null;
}

export interface Connection {
  id: string;
  name: string;
  host: string;
  port: number;
  username: string;
  default_database?: string | null;
  is_active: boolean;
  index_ready: boolean;
  schema_synced_at?: string | null;
}

export interface Database {
  id: string;
  connection_id: string;
  name: string;
  index_ready: boolean;
  table_count: number;
  synced_at?: string | null;
}

export interface Health {
  status: string;
  service: string;
  version: string;
}

export interface ModelStatus {
  configured: boolean;
  reachable: boolean;
  provider: string;
  model: string;
  detail?: string | null;
}
