import { ArrowUp, LoaderCircle } from "lucide-react";
import * as React from "react";

interface ComposerProps {
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  disabled?: boolean;
  placeholder?: string;
}

export function Composer({ value, onChange, onSend, disabled, placeholder }: ComposerProps) {
  const textareaRef = React.useRef<HTMLTextAreaElement>(null);

  const handleChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    onChange(e.target.value);
    autosize(e.target);
  };

  React.useEffect(() => {
    if (textareaRef.current) autosize(textareaRef.current);
  }, [value]);

  const autosize = (el: HTMLTextAreaElement) => {
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      onSend();
    }
  };

  return (
    <form
      className="composer-box"
      onSubmit={(event) => {
        event.preventDefault();
        onSend();
      }}
    >
      <div className="flex items-end gap-3">
        <textarea
          ref={textareaRef}
          value={value}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          placeholder={placeholder}
          aria-label="Message the database assistant"
          className="composer-input"
          rows={2}
          spellCheck={false}
          autoComplete="off"
        />
        <button
          type="submit"
          disabled={disabled || value.trim().length === 0}
          className="send-button"
          aria-label={disabled ? "Assistant is working" : "Send message"}
          title="Send message"
        >
          {disabled ? <LoaderCircle size={17} className="animate-spin" /> : <ArrowUp size={18} />}
        </button>
      </div>
    </form>
  );
}
