import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Database as DatabaseIcon,
  Menu,
  MessageSquarePlus,
  RefreshCw,
  Server,
  Sparkles,
  X,
} from "lucide-react";
import { ChatMessage } from "@/components/ChatMessage";
import { Composer } from "@/components/Composer";
import { ConfirmationDialog } from "@/components/ConfirmationDialog";
import { cn } from "@/components/ui";
import { api } from "@/lib/api";
import type {
  ChatMessage as ChatMessageType,
  ChatQueryResponse,
  Connection,
  Conversation,
  Database,
  ModelStatus,
} from "@/types";

const suggestions = [
  "List my databases",
  "Test my database connection",
  "How many students scored above 80?",
];

interface PendingConfirmation {
  token: string;
  action: string;
  target: string;
  conversationId: string;
}

function App() {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [databases, setDatabases] = useState<Database[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentConversationId, setCurrentConversationId] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [activeConnectionId, setActiveConnectionId] = useState<string | null>(null);
  const [activeDatabase, setActiveDatabase] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageType[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [connectionsLoading, setConnectionsLoading] = useState(false);
  const [conversationsLoading, setConversationsLoading] = useState(false);
  const [databasesLoading, setDatabasesLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryMessage, setRetryMessage] = useState<string | null>(null);
  const [modelStatus, setModelStatus] = useState<ModelStatus | null>(null);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirmation | null>(null);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const messageListEnd = useRef<HTMLDivElement>(null);
  const historyRequestId = useRef(0);
  const databaseRequestId = useRef(0);

  const activeConnection = connections.find((connection) => connection.id === activeConnectionId);
  const isBusy = loading || Boolean(pendingConfirm);
  const modelLabel = modelStatus
    ? modelStatus.provider === "mock" || !modelStatus.configured
      ? "Local mock"
      : "Qwen configured"
    : "Status unavailable";
  const modelIsConfigured = Boolean(modelStatus?.configured && modelStatus.provider !== "mock");

  const loadConnections = async () => {
    setConnectionsLoading(true);
    try {
      const result = await api.listConnections();
      setConnections(result);
      setActiveConnectionId((current) => {
        if (current && result.some((connection) => connection.id === current)) return current;
        return result.length === 1 ? result[0].id : null;
      });
    } catch {
      setError("Couldn't load connections. Check that the backend is running, then refresh.");
    } finally {
      setConnectionsLoading(false);
    }
  };

  const loadConversations = async () => {
    setConversationsLoading(true);
    try {
      setConversations(await api.listConversations());
    } catch {
      setError("Couldn't load conversation history. Refresh to try again.");
    } finally {
      setConversationsLoading(false);
    }
  };

  const loadDatabases = async (connectionId: string | null) => {
    const requestId = ++databaseRequestId.current;
    if (!connectionId) {
      setDatabases([]);
      setDatabasesLoading(false);
      return;
    }

    setDatabasesLoading(true);
    try {
      const result = await api.listDatabases(connectionId);
      if (requestId === databaseRequestId.current) setDatabases(result);
    } catch {
      if (requestId === databaseRequestId.current) {
        setDatabases([]);
        setError("Couldn't discover databases. Check MySQL availability and permissions, then refresh.");
      }
    } finally {
      if (requestId === databaseRequestId.current) setDatabasesLoading(false);
    }
  };

  const refreshModelStatus = async () => {
    try {
      setModelStatus(await api.modelStatus());
    } catch {
      setModelStatus(null);
    }
  };

  const refreshWorkspace = async () => {
    setError(null);
    setRefreshing(true);
    await Promise.all([
      loadConnections(),
      loadConversations(),
      refreshModelStatus(),
      loadDatabases(activeConnectionId),
    ]);
    setRefreshing(false);
  };

  const selectConversation = async (conversation: Conversation) => {
    const requestId = ++historyRequestId.current;
    setCurrentConversationId(conversation.id);
    setSessionId(conversation.session_id);
    setActiveConnectionId(conversation.connection_id ?? null);
    setActiveDatabase(conversation.active_database ?? null);
    setMessages([]);
    setPendingConfirm(null);
    setError(null);
    setRetryMessage(null);
    setMobileSidebarOpen(false);

    try {
      const loadedMessages = await api.getMessages(conversation.id);
      if (requestId !== historyRequestId.current) return;
      setMessages(loadedMessages);
      const firstUserMessage = loadedMessages.find((message) => message.role === "user");
      if (firstUserMessage && !conversation.title) {
        setConversations((current) =>
          current.map((item) =>
            item.id === conversation.id
              ? { ...item, title: firstUserMessage.content.slice(0, 64) }
              : item
          )
        );
      }
    } catch {
      if (requestId === historyRequestId.current) {
        setError("Couldn't open this conversation. Refresh the workspace and try again.");
      }
    }
  };

  const newConversation = () => {
    historyRequestId.current += 1;
    setCurrentConversationId(null);
    setMessages([]);
    setPendingConfirm(null);
    setError(null);
    setRetryMessage(null);
    setMobileSidebarOpen(false);
  };

  const selectConnection = (connectionId: string) => {
    if (connectionId === activeConnectionId) return;
    setActiveConnectionId(connectionId);
    setActiveDatabase(null);
    newConversation();
  };

  const selectDatabase = (database: Database) => {
    if (database.name === activeDatabase) return;
    setActiveDatabase(database.name);
    newConversation();
  };

  const rememberConversation = (
    response: ChatQueryResponse,
    title: string,
    connectionId: string | null
  ) => {
    const now = new Date().toISOString();
    setConversations((current) => {
      const previous = current.find((item) => item.id === response.conversation_id);
      const conversation: Conversation = {
        id: response.conversation_id,
        session_id: response.session_id,
        connection_id: connectionId,
        active_database: response.active_database ?? null,
        title: previous?.title || title.slice(0, 64),
        created_at: previous?.created_at || now,
        updated_at: now,
      };
      return [conversation, ...current.filter((item) => item.id !== response.conversation_id)];
    });
  };

  const sendMessage = async (text: string, isRetry = false) => {
    if (!text || loading || pendingConfirm) return;
    if (!isRetry) {
      const userMessage: ChatMessageType = {
        id: crypto.randomUUID(),
        role: "user",
        content: text,
        created_at: new Date().toISOString(),
      };
      setMessages((current) => [...current, userMessage]);
    }
    setError(null);
    setRetryMessage(null);
    setLoading(true);

    try {
      const response = await api.chatQuery({
        message: text,
        conversation_id: currentConversationId || undefined,
        session_id: sessionId || undefined,
        connection_id: activeConnectionId || undefined,
        active_database: activeDatabase || undefined,
      });

      setSessionId(response.session_id);
      setCurrentConversationId(response.conversation_id);
      if (response.active_database) setActiveDatabase(response.active_database);
      rememberConversation(
        response,
        messages.find((message) => message.role === "user")?.content || text,
        activeConnectionId
      );
      setMessages((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: response.message,
          created_at: new Date().toISOString(),
        },
      ]);

      if (response.confirmation_required) {
        if (response.confirmation_token) {
          setPendingConfirm({
            token: response.confirmation_token,
            action: response.confirmation_action || "drop",
            target:
              response.confirmation_target ||
              response.active_database ||
              "the requested database",
            conversationId: response.conversation_id,
          });
        } else {
          setError("The assistant couldn't prepare a safe confirmation. Please send the request again.");
        }
      }
      void loadDatabases(activeConnectionId);
    } catch {
      setError("Couldn't reach the assistant. Check your connection, then retry the request.");
      setRetryMessage(text);
    } finally {
      setLoading(false);
    }
  };

  const handleSend = async () => {
    const text = input.trim();
    if (!text || isBusy) return;
    setInput("");
    await sendMessage(text);
  };

  const handleConfirm = async () => {
    if (!pendingConfirm || loading) return;
    const confirmation = pendingConfirm;
    setLoading(true);
    setError(null);
    try {
      const response = await api.chatConfirm({ token: confirmation.token });
      setCurrentConversationId(response.conversation_id || confirmation.conversationId);
      setMessages((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: response.message,
          created_at: new Date().toISOString(),
        },
      ]);
      if (
        confirmation.action === "drop" &&
        activeDatabase?.toLowerCase() === confirmation.target.toLowerCase()
      ) {
        setActiveDatabase(null);
      }
      setPendingConfirm(null);
      await Promise.all([
        loadConnections(),
        loadConversations(),
        loadDatabases(activeConnectionId),
      ]);
    } catch {
      setPendingConfirm(null);
      setError("Couldn't verify the confirmation result. Refresh the workspace before taking further action.");
    } finally {
      setLoading(false);
    }
  };

  const handleCancelConfirm = () => {
    setPendingConfirm(null);
  };

  useEffect(() => {
    void loadConnections();
    void loadConversations();
    void refreshModelStatus();
  }, []);

  useEffect(() => {
    void loadDatabases(activeConnectionId);
  }, [activeConnectionId]);

  useEffect(() => {
    messageListEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, loading]);

  return (
    <div className="app-shell flex h-dvh flex-col overflow-hidden">
      <header className="app-header z-20 flex h-[68px] shrink-0 items-center justify-between border-b border-white/[0.07] px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            className="icon-button md:hidden"
            onClick={() => setMobileSidebarOpen((open) => !open)}
            aria-label={mobileSidebarOpen ? "Close workspace menu" : "Open workspace menu"}
            aria-expanded={mobileSidebarOpen}
          >
            {mobileSidebarOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
          <div className="brand-mark">
            <DatabaseIcon size={19} strokeWidth={1.8} />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold tracking-tight text-slate-100">
              Querycraft
            </div>
            <div className="hidden text-[11px] text-slate-500 sm:block">
              Natural-language database workspace
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3 sm:gap-5">
          <div className="hidden min-w-0 items-center gap-2 sm:flex">
            <span className={cn("status-dot", activeConnection ? "status-dot-live" : "status-dot-idle")} />
            <div className="min-w-0 text-right">
              <p className="max-w-48 truncate text-xs font-medium text-slate-300">
                {activeConnection?.name || "No connection selected"}
              </p>
              <p className="max-w-48 truncate text-[11px] text-slate-500">
                {activeDatabase || "No database selected"}
              </p>
            </div>
          </div>
          <div className="hidden h-8 w-px bg-white/[0.08] sm:block" />
          <div className="flex items-center gap-2">
            <span
              className={cn(
                "status-dot",
                modelIsConfigured ? "status-dot-model" : "status-dot-idle"
              )}
            />
            <div>
              <p className="text-[10px] uppercase tracking-[0.13em] text-slate-500">Model</p>
              <p className="text-xs font-medium text-slate-300">{modelLabel}</p>
            </div>
          </div>
          <button
            type="button"
            className="icon-button"
            onClick={() => void refreshWorkspace()}
            disabled={refreshing}
            aria-label="Refresh workspace"
            title="Refresh workspace"
          >
            <RefreshCw size={16} className={refreshing ? "animate-spin" : ""} />
          </button>
        </div>
      </header>

      {mobileSidebarOpen && (
        <button
          type="button"
          className="fixed inset-0 z-30 bg-black/55 md:hidden"
          aria-label="Close workspace menu"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      <div className="flex min-h-0 flex-1">
        <aside
          className={cn(
            "workspace-sidebar fixed inset-y-0 left-0 z-40 flex w-[292px] shrink-0 flex-col border-r border-white/[0.07] pt-[68px] transition-transform duration-200 md:static md:z-0 md:translate-x-0 md:pt-0",
            mobileSidebarOpen ? "translate-x-0" : "-translate-x-full"
          )}
          aria-label="Workspace navigation"
        >
          <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-4">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-slate-500">
                Workspace
              </p>
              <p className="mt-1 text-sm font-medium text-slate-200">Your data, in context</p>
            </div>
            <button
              type="button"
              className="icon-button md:hidden"
              onClick={() => setMobileSidebarOpen(false)}
              aria-label="Close workspace menu"
            >
              <X size={17} />
            </button>
          </div>

          <div className="sidebar-scroll min-h-0 flex-1 space-y-7 overflow-y-auto px-3 py-5">
            <section aria-labelledby="connections-heading">
              <div className="section-heading">
                <h2 id="connections-heading">Connections</h2>
                <span className="section-count">{connections.length}</span>
              </div>
              <div className="mt-2 space-y-1">
                {connections.map((connection) => (
                  <button
                    key={connection.id}
                    type="button"
                    onClick={() => selectConnection(connection.id)}
                    disabled={isBusy}
                    aria-pressed={activeConnectionId === connection.id}
                    className={cn(
                      "connection-row",
                      activeConnectionId === connection.id && "connection-row-active"
                    )}
                  >
                    <span className="connection-icon">
                      <Server size={15} />
                    </span>
                    <span className="min-w-0 flex-1 text-left">
                      <span className="block truncate text-[13px] font-medium">{connection.name}</span>
                      <span className="mt-0.5 block truncate text-[11px] text-slate-500">
                        {connection.host}:{connection.port}
                      </span>
                    </span>
                    {activeConnectionId === connection.id && (
                      <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-300" />
                    )}
                  </button>
                ))}
                {connectionsLoading && connections.length === 0 && (
                  <p className="px-3 py-3 text-xs text-slate-500">Loading connections…</p>
                )}
                {!connectionsLoading && connections.length === 0 && (
                  <div className="empty-sidebar-card">
                    <Server size={17} className="text-slate-600" />
                    <p>No connections yet</p>
                    <span>Ask in chat to connect a MySQL database.</span>
                  </div>
                )}
              </div>
            </section>

            <section aria-labelledby="databases-heading">
              <div className="section-heading">
                <h2 id="databases-heading">Databases</h2>
                {activeDatabase && <span className="section-current">Active in chat</span>}
              </div>
              <div className="mt-2 space-y-1">
                {databases.map((database) => (
                  <button
                    key={database.id}
                    type="button"
                    onClick={() => selectDatabase(database)}
                    disabled={isBusy || databasesLoading}
                    aria-label={`Select database ${database.name}`}
                    aria-pressed={activeDatabase === database.name}
                    className={cn(
                      "database-row",
                      activeDatabase === database.name && "database-row-active"
                    )}
                  >
                    <DatabaseIcon size={15} className="shrink-0" />
                    <span className="min-w-0 flex-1 truncate text-[13px]">{database.name}</span>
                    <span
                      className={cn(
                        "index-indicator",
                        database.index_ready ? "index-indicator-ready" : "index-indicator-pending"
                      )}
                    >
                      {database.index_ready ? "Indexed" : "Pending"}
                    </span>
                  </button>
                ))}
                {databasesLoading && databases.length === 0 && (
                  <p className="px-3 py-3 text-xs text-slate-500">Loading databases…</p>
                )}
                {!databasesLoading && activeConnectionId && databases.length === 0 && (
                  <div className="empty-sidebar-card">
                    <DatabaseIcon size={17} className="text-slate-600" />
                    <p>No databases found</p>
                    <span>Check that MySQL is running and this account can list databases.</span>
                  </div>
                )}
                {!activeConnectionId && (
                  <p className="px-3 py-3 text-xs leading-5 text-slate-500">
                    Select a connection to view its registered databases.
                  </p>
                )}
              </div>
              {activeConnectionId && (
                <p className="px-3 pt-2 text-[10px] leading-4 text-slate-600">
                  Choose a database to use in chat.
                </p>
              )}
            </section>

            <section aria-labelledby="history-heading">
              <div className="section-heading">
                <h2 id="history-heading">Recent conversations</h2>
                <span className="section-count">{conversations.length}</span>
              </div>
              <div className="mt-2 space-y-1">
                {conversations.map((conversation) => (
                  <button
                    key={conversation.id}
                    type="button"
                    onClick={() => void selectConversation(conversation)}
                    disabled={isBusy}
                    aria-current={currentConversationId === conversation.id ? "page" : undefined}
                    className={cn(
                      "conversation-row",
                      currentConversationId === conversation.id && "conversation-row-active"
                    )}
                  >
                    <span className="conversation-icon">
                      <MessageSquarePlus size={14} />
                    </span>
                    <span className="min-w-0 flex-1 truncate text-left text-[12px]">
                      {conversation.title || "New conversation"}
                    </span>
                  </button>
                ))}
                {conversationsLoading && conversations.length === 0 && (
                  <p className="px-3 py-3 text-xs text-slate-500">Loading history…</p>
                )}
                {!conversationsLoading && conversations.length === 0 && (
                  <p className="px-3 py-3 text-xs text-slate-500">Your conversations will appear here.</p>
                )}
                <button
                  type="button"
                  onClick={newConversation}
                  disabled={isBusy}
                  className="new-conversation-button"
                >
                  <span className="flex h-6 w-6 items-center justify-center rounded-md bg-white/[0.06]">
                    <MessageSquarePlus size={13} />
                  </span>
                  New conversation
                </button>
              </div>
            </section>
          </div>

          <div className="border-t border-white/[0.06] px-5 py-3">
            <p className="text-[10px] leading-4 text-slate-600">
              Local development session · No sign-in enabled
            </p>
          </div>
        </aside>

        <main className="workspace-main flex min-w-0 flex-1 flex-col">
          <div className="message-scroll flex-1 overflow-y-auto px-4 py-6 sm:px-8 sm:py-9">
            <div className="mx-auto w-full max-w-[780px]">
              {error && (
                <div
                  role="alert"
                  className="mb-6 flex items-start gap-3 rounded-xl border border-rose-400/20 bg-rose-400/[0.07] px-4 py-3 text-sm text-rose-200"
                >
                  <span className="mt-0.5 h-2 w-2 shrink-0 rounded-full bg-rose-300" />
                  <p className="flex-1 leading-5">{error}</p>
                  {retryMessage && (
                    <button
                      type="button"
                      className="shrink-0 font-medium text-rose-100 underline decoration-rose-200/40 underline-offset-4 hover:text-white"
                      onClick={() => void sendMessage(retryMessage, true)}
                      disabled={loading}
                    >
                      Retry
                    </button>
                  )}
                  <button
                    type="button"
                    className="icon-button -mr-2 -mt-2 h-8 w-8"
                    aria-label="Dismiss error"
                    onClick={() => {
                      setError(null);
                      setRetryMessage(null);
                    }}
                  >
                    <X size={15} />
                  </button>
                </div>
              )}

              {messages.length === 0 ? (
                <div className="welcome-panel">
                  <div className="welcome-icon">
                    <Sparkles size={21} />
                  </div>
                  <p className="welcome-eyebrow">YOUR DATABASE, IN PLAIN LANGUAGE</p>
                  <h1>What would you like to know?</h1>
                  <p className="welcome-description">
                    Ask a question or describe a database task. Your requests are handled securely by
                    the backend; generated SQL and internal details stay out of the conversation.
                  </p>
                  {!activeConnection && (
                    <div className="connection-hint">
                      <Server size={15} />
                      <span>Select a connection in the workspace sidebar to get started.</span>
                    </div>
                  )}
                  {activeConnection && !activeDatabase ? (
                    <div className="w-full">
                      <div className="connection-hint">
                        <DatabaseIcon size={15} />
                        <span>Which database would you like to use?</span>
                      </div>
                      {databasesLoading ? (
                        <p className="mt-4 text-xs text-slate-500" role="status">
                          Discovering databases…
                        </p>
                      ) : databases.length > 0 ? (
                        <div className="suggestion-grid">
                          {databases.map((database) => (
                            <button
                              key={database.id}
                              type="button"
                              onClick={() => selectDatabase(database)}
                              disabled={isBusy}
                              className="suggestion-card"
                              aria-label={`Choose database ${database.name}`}
                            >
                              <span className="flex items-center gap-2">
                                <DatabaseIcon size={14} className="shrink-0 text-cyan-300" />
                                <span className="truncate">{database.name}</span>
                              </span>
                              <ArrowUp size={14} className="rotate-45 text-slate-500" />
                            </button>
                          ))}
                        </div>
                      ) : (
                        <p className="mt-4 text-xs text-slate-500">
                          No accessible databases were found for this connection.
                        </p>
                      )}
                    </div>
                  ) : (
                    <div className="suggestion-grid">
                      {suggestions.map((suggestion) => (
                        <button
                          key={suggestion}
                          type="button"
                          onClick={() => setInput(suggestion)}
                          disabled={isBusy}
                          className="suggestion-card"
                        >
                          <span>{suggestion}</span>
                          <ArrowUp size={14} className="rotate-45 text-slate-500" />
                        </button>
                      ))}
                    </div>
                  )}
                  <p className="privacy-note">Never include passwords or API keys in chat.</p>
                </div>
              ) : (
                <div role="log" aria-label="Conversation messages" aria-live="polite" className="space-y-5">
                  {messages.map((message) => (
                    <ChatMessage key={message.id} message={message} />
                  ))}
                  {loading && (
                    <div className="assistant-working" role="status" aria-live="polite">
                      <span className="working-indicator">
                        <span />
                        <span />
                        <span />
                      </span>
                      <span>Thinking through your request…</span>
                    </div>
                  )}
                  <div ref={messageListEnd} />
                </div>
              )}
            </div>
          </div>

          <div className="composer-dock shrink-0 px-4 pb-4 pt-3 sm:px-8 sm:pb-6">
            <div className="mx-auto max-w-[780px]">
              {pendingConfirm && (
                <div className="mb-3 flex items-center gap-2 rounded-lg border border-amber-300/15 bg-amber-200/[0.05] px-3 py-2 text-xs text-amber-100/80">
                  <span className="h-1.5 w-1.5 rounded-full bg-amber-300" />
                  Review the confirmation before continuing.
                </div>
              )}
              <Composer
                value={input}
                onChange={setInput}
                onSend={handleSend}
                disabled={isBusy}
                placeholder={
                  isBusy
                    ? pendingConfirm
                      ? "Confirm or cancel the pending action…"
                      : "Working on your request…"
                    : activeConnection
                      ? activeDatabase
                        ? "Ask about your database…"
                        : "Choose a database, or ask to list databases…"
                      : "Select a connection, then ask a question…"
                }
              />
              <p className="mt-2 text-center text-[10px] text-slate-600">
                Enter to send <span className="px-1">·</span> Shift+Enter for a new line
                <span className="hidden sm:inline"> <span className="px-1">·</span> No SQL editor required</span>
              </p>
            </div>
          </div>
        </main>
      </div>

      {pendingConfirm && (
        <ConfirmationDialog
          open
          action={pendingConfirm.action}
          target={pendingConfirm.target}
          onConfirm={() => void handleConfirm()}
          onCancel={handleCancelConfirm}
          busy={loading}
        />
      )}
    </div>
  );
}

export default App;
