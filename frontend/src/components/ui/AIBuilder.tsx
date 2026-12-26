import { useEffect, useRef, useState } from "react";

import {
  Sparkles,
  Send,
  LoaderCircle,
  AlertCircle,
} from "lucide-react";

import { aiLabel, useAI } from "../../hooks/useAI";
import type { ChatMessage } from "../../types/agent";


interface AIBuilderProps {
  messages: ChatMessage[];
  loading: boolean;
  error: string;
  onSend: (message: string) => Promise<void>;
}


function AIBuilder({
  messages,
  loading,
  error,
  onSend,
}: AIBuilderProps) {

  const ai = useAI();
  const [input, setInput] = useState("");

  const conversationRef = useRef<HTMLDivElement>(null);


  useEffect(() => {

    const container = conversationRef.current;

    if (container) {
      container.scrollTop = container.scrollHeight;
    }

  }, [messages, loading]);


  const handleSend = () => {

    if (!input.trim() || loading) {
      return;
    }

    void onSend(input);

    setInput("");
  };


  return (
    <section
      className="
        flex h-[560px] flex-col overflow-hidden
        rounded-2xl border border-border
        bg-white shadow-sm
      "
    >
      {/* Header */}

      <div
        className="
          flex items-center justify-between
          border-b border-border p-6
        "
      >
        <div className="flex items-center gap-3">

          <Sparkles
            size={28}
            className="text-primary"
          />

          <h2 className="text-2xl font-bold text-heading">
            Assistant de règles
          </h2>

        </div>

        <span
          className="
            rounded-full bg-primary-light
            px-3 py-1 text-xs font-semibold
            text-primary
          "
        >
          {ai ? aiLabel(ai) : "IA"}
        </span>
      </div>


      {/* Conversation */}

      <div
        ref={conversationRef}
        role="log"
        aria-live="polite"
        className="
          flex flex-1 flex-col gap-5
          overflow-y-auto p-5
        "
      >
        {messages.map((message, index) => (

          <div
            key={index}
            className={`
              flex items-start gap-3
              ${
                message.role === "user"
                  ? "justify-end"
                  : "justify-start"
              }
            `}
          >
            {message.role === "assistant" && (

              <div
                className="
                  flex h-9 w-9 shrink-0
                  items-center justify-center
                  rounded-xl bg-primary-light
                "
              >
                <Sparkles
                  size={19}
                  className="text-primary"
                />
              </div>

            )}

            <div
              className={`
                max-w-[85%] whitespace-pre-wrap
                break-words rounded-2xl px-4 py-3
                text-[15px] leading-relaxed
                ${
                  message.role === "user"
                    ? "bg-primary-light text-heading"
                    : "bg-gray-100 text-heading"
                }
              `}
            >
              {message.content}
            </div>

          </div>
        ))}


        {loading && (

          <div
            className="
              flex items-center gap-3
              text-sm text-muted
            "
          >
            <LoaderCircle
              size={20}
              className="animate-spin text-primary"
            />

            Analyse de ta demande…
          </div>

        )}


        {error && (

          <div
            role="alert"
            className="
              flex items-center gap-2
              rounded-xl bg-red-50 p-3
              text-sm text-red-700
            "
          >
            <AlertCircle size={20} />
            {error}
          </div>

        )}

      </div>


      {/* Message input */}

      <div className="border-t border-border p-4">

        <div
          className="
            flex items-center gap-3 rounded-xl
            border border-gray-300 p-2
            focus-within:border-primary
            focus-within:ring-2
            focus-within:ring-emerald-100
          "
        >
          <input
            type="text"
            value={input}
            maxLength={2000}
            disabled={loading}
            aria-label="Message à l’assistant de règles"
            placeholder="Demande un changement de seuil…"
            onChange={(event) =>
              setInput(event.target.value)
            }
            onKeyDown={(event) => {
              if (
                event.key === "Enter" &&
                !event.nativeEvent.isComposing
              ) {
                handleSend();
              }
            }}
            className="
              min-w-0 flex-1 bg-transparent
              px-3 py-2 text-sm outline-none
            "
          />

          <button
            type="button"
            aria-label="Envoyer le message"
            disabled={!input.trim() || loading}
            onClick={handleSend}
            className="
              flex h-11 w-11 shrink-0
              items-center justify-center
              rounded-xl bg-primary text-white
              transition-colors hover:bg-primary-dark
            "
          >
            <Send size={20} />
          </button>

        </div>

      </div>

    </section>
  );
}

export default AIBuilder;