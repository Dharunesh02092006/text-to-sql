import { Sparkles, UserRound } from "lucide-react";
import { type ChatMessage } from "@/types";
import { cn } from "@/components/ui";

export function ChatMessage({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  const timestamp = new Date(message.created_at);
  const time = Number.isNaN(timestamp.getTime())
    ? ""
    : timestamp.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

  return (
    <article
      aria-label={isUser ? "Your message" : "Assistant response"}
      className={cn("message-row", isUser ? "message-row-user" : "message-row-assistant")}
    >
      {!isUser && (
        <span className="message-avatar message-avatar-assistant" aria-hidden="true">
          <Sparkles size={14} />
        </span>
      )}
      <div className={cn("message-column", isUser && "message-column-user")}>
        <div className={cn("message-meta", isUser && "message-meta-user")}>
          <span>{isUser ? "You" : "Assistant"}</span>
          {time && <time dateTime={message.created_at}>{time}</time>}
        </div>
        <div className={cn("message-bubble", isUser ? "message-bubble-user" : "message-bubble-assistant")}>
          {message.content}
        </div>
      </div>
      {isUser && (
        <span className="message-avatar message-avatar-user" aria-hidden="true">
          <UserRound size={14} />
        </span>
      )}
    </article>
  );
}
