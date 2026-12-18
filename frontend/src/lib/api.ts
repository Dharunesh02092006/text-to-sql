/**
 * API client for the Natural Language Database Assistant backend.
 *
 * All database operations are initiated through the chat endpoint.
 * Credentials and secrets are never returned by the API and are never
 * stored in frontend state.
 */
/// <reference types="vite/client" />

import type {
  ChatConfirmRequest,
  ChatConfirmResponse,
  ChatMessage,
  ChatQueryRequest,
  ChatQueryResponse,
  Connection,
  Conversation,
  Database,
} from "@/types";

const API_BASE = import.meta.env.VITE_API_BASE || "/api";

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...options.headers,
  };
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    let detail = "";
    try {
      const body = await res.json();
      detail = body.detail || body.error || "";
    } catch {
      detail = res.statusText;
    }
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return res.json();
}

export const api = {
  health: () =>
    request<{ status: string; service: string; version: string }>("/health"),

  modelStatus: () =>
    request<{
      configured: boolean;
      reachable: boolean;
      provider: string;
      model: string;
      detail?: string | null;
    }>("/model/status"),

  listConnections: () => request<Connection[]>("/connections"),

  listDatabases: (connectionId: string) =>
    request<Database[]>(`/connections/${encodeURIComponent(connectionId)}/databases`),

  listConversations: () => request<Conversation[]>("/conversations"),

  getMessages: (conversationId: string) =>
    request<ChatMessage[]>(
      `/conversations/${encodeURIComponent(conversationId)}/messages`
    ),

  chatQuery: (body: ChatQueryRequest) =>
    request<ChatQueryResponse>("/chat/query", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  chatConfirm: (body: ChatConfirmRequest) =>
    request<ChatConfirmResponse>("/chat/confirm", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
