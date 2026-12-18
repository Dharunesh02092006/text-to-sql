// Runtime validation coverage for: conversational chat and SQL-safe rendering
// @vitest-environment jsdom

import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const apiMocks = vi.hoisted(() => ({
  modelStatus: vi.fn(),
  listConnections: vi.fn(),
  listConversations: vi.fn(),
  listDatabases: vi.fn(),
  getMessages: vi.fn(),
  chatQuery: vi.fn(),
  chatConfirm: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ api: apiMocks }));

describe("chat workspace", () => {
  beforeEach(() => {
    apiMocks.modelStatus.mockResolvedValue({
      configured: false,
      reachable: false,
      provider: "mock",
      model: "test-model",
    });
    apiMocks.listConnections.mockResolvedValue([]);
    apiMocks.listConversations.mockResolvedValue([]);
    apiMocks.listDatabases.mockResolvedValue([]);
    apiMocks.getMessages.mockResolvedValue([]);
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("sends a chat request and displays only its conversational answer", async () => {
    apiMocks.chatQuery.mockResolvedValue({
      conversation_id: "conversation-1",
      session_id: "session-1",
      message: "There are 12 students who scored above 80.",
      operation_status: "DATA_QUERY",
      confirmation_required: false,
      data: { sql: "SELECT COUNT(*) FROM students WHERE marks > 80" },
    });

    render(<App />);

    const composer = screen.getByLabelText("Message the database assistant");
    fireEvent.change(composer, { target: { value: "How many students scored above 80?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByText("There are 12 students who scored above 80.")).toBeInTheDocument();
    expect(screen.queryByText(/SELECT COUNT/i)).not.toBeInTheDocument();
    expect(screen.queryByText("DATA_QUERY")).not.toBeInTheDocument();
    await waitFor(() => {
      expect(apiMocks.chatQuery).toHaveBeenCalledWith(
        expect.objectContaining({ message: "How many students scored above 80?" })
      );
    });
  });

  it("discovers databases for the only connection and asks the user to select one", async () => {
    apiMocks.listConnections.mockResolvedValue([
      {
        id: "connection-1",
        name: "Local MySQL",
        host: "127.0.0.1",
        port: 3306,
        username: "test",
        default_database: "college_db",
        is_active: true,
        index_ready: false,
      },
    ]);
    apiMocks.listDatabases.mockResolvedValue([
      {
        id: "database-1",
        connection_id: "connection-1",
        name: "college_db",
        index_ready: false,
        table_count: 0,
      },
    ]);
    apiMocks.chatQuery.mockResolvedValue({
      conversation_id: "conversation-2",
      session_id: "session-2",
      message: "I found the students table.",
      active_database: "college_db",
      confirmation_required: false,
    });

    render(<App />);

    expect(await screen.findByText("Which database would you like to use?")).toBeInTheDocument();
    await waitFor(() => expect(apiMocks.listDatabases).toHaveBeenCalledWith("connection-1"));
    fireEvent.click(screen.getByRole("button", { name: "Choose database college_db" }));
    expect(await within(screen.getByRole("banner")).findByText("college_db")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Message the database assistant"), {
      target: { value: "Show my students" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByText("I found the students table.")).toBeInTheDocument();
    expect(apiMocks.chatQuery).toHaveBeenCalledWith(
      expect.objectContaining({
        connection_id: "connection-1",
        active_database: "college_db",
      })
    );
  });

  it("restores conversation connection and database context before sending", async () => {
    apiMocks.listConnections.mockResolvedValue([
      {
        id: "connection-history",
        name: "History MySQL",
        host: "127.0.0.1",
        port: 3306,
        username: "test",
        default_database: "school",
        is_active: true,
        index_ready: false,
      },
    ]);
    apiMocks.listConversations.mockResolvedValue([
      {
        id: "conversation-history",
        session_id: "session-history",
        connection_id: "connection-history",
        active_database: "school",
        title: "How many students scored above 80?",
        created_at: "2026-01-01T10:00:00Z",
        updated_at: "2026-01-01T10:05:00Z",
      },
    ]);
    apiMocks.getMessages.mockResolvedValue([
      {
        id: "message-1",
        role: "user",
        content: "How many students scored above 80?",
        created_at: "2026-01-01T10:00:00Z",
      },
      {
        id: "message-2",
        role: "assistant",
        content: "There are 12 matching records.",
        created_at: "2026-01-01T10:05:00Z",
      },
    ]);
    apiMocks.chatQuery.mockResolvedValue({
      conversation_id: "conversation-history",
      session_id: "session-history",
      message: "There are 14 matching records.",
      active_database: "school",
      confirmation_required: false,
    });

    render(<App />);
    const navigation = screen.getByLabelText("Workspace navigation");
    fireEvent.click(
      await within(navigation).findByRole("button", { name: "How many students scored above 80?" })
    );
    expect(await screen.findByText("There are 12 matching records.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Message the database assistant"), {
      target: { value: "Count them again" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    await screen.findByText("There are 14 matching records.");
    expect(apiMocks.chatQuery).toHaveBeenCalledWith(
      expect.objectContaining({
        conversation_id: "conversation-history",
        session_id: "session-history",
        connection_id: "connection-history",
        active_database: "school",
      })
    );
  });

  it("shows the confirmation result in chat after a destructive action", async () => {
    apiMocks.chatQuery.mockResolvedValue({
      conversation_id: "conversation-drop",
      session_id: "session-drop",
      message: "Dropping archive_db cannot be undone. Confirm to proceed.",
      active_database: "archive_db",
      confirmation_required: true,
      confirmation_token: "confirmation-token",
    });
    apiMocks.chatConfirm.mockResolvedValue({
      ok: true,
      message: "The database archive_db has been dropped.",
      conversation_id: "conversation-drop",
    });

    render(<App />);
    fireEvent.change(screen.getByLabelText("Message the database assistant"), {
      target: { value: "Drop archive_db" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByRole("alertdialog")).toHaveTextContent("archive_db");
    fireEvent.click(screen.getByRole("button", { name: "Confirm deletion" }));

    expect(await screen.findByText("The database archive_db has been dropped.")).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("shows an update-specific confirmation before applying a record change", async () => {
    apiMocks.chatQuery.mockResolvedValue({
      conversation_id: "conversation-update",
      session_id: "session-update",
      message: "Review the requested update to 'college_db.students'. Confirm it to apply the change.",
      active_database: "college_db",
      confirmation_required: true,
      confirmation_action: "update_record",
      confirmation_target: "college_db.students",
      confirmation_token: "update-token",
    });
    apiMocks.chatConfirm.mockResolvedValue({
      ok: true,
      message: "MySQL committed the update successfully. 1 row(s) were affected.",
      conversation_id: "conversation-update",
    });

    render(<App />);
    fireEvent.change(screen.getByLabelText("Message the database assistant"), {
      target: { value: "Update student 7's phone number" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByRole("alertdialog")).toHaveTextContent("Confirm database update");
    fireEvent.click(screen.getByRole("button", { name: "Confirm update" }));

    expect(await screen.findByText("MySQL committed the update successfully. 1 row(s) were affected."))
      .toBeInTheDocument();
  });

  it("keeps request failures safe and offers a retry without duplicating the user message", async () => {
    apiMocks.chatQuery
      .mockRejectedValueOnce(new Error("internal database error"))
      .mockResolvedValueOnce({
        conversation_id: "conversation-retry",
        session_id: "session-retry",
        message: "Here are your databases.",
        confirmation_required: false,
      });

    render(<App />);
    fireEvent.change(screen.getByLabelText("Message the database assistant"), {
      target: { value: "List my databases" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't reach the assistant");
    expect(screen.queryByText("internal database error")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByText("Here are your databases.")).toBeInTheDocument();
    expect(within(screen.getByRole("log")).getAllByText("List my databases")).toHaveLength(1);
  });
});
