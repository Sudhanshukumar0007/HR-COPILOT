import { useState } from "react";
import { sendMessage } from "../api/client";
import MessageBubble from "../components/MessageBubble";

function newThreadId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return `thread-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export default function Chat({ user }) {
  const [threadId, setThreadId] = useState(newThreadId);
  const [messages, setMessages] = useState([
    {
      id: "welcome",
      role: "assistant",
      content: `Hi ${user?.full_name || user?.username || "there"}! Ask me about HR policies, leave balances, or requesting leave.`,
      sources: [],
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || loading) return;

    setError("");
    const userMsg = { id: `u-${Date.now()}`, role: "user", content: trimmed };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const response = await sendMessage(trimmed, threadId);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: response.answer,
          sources: response.sources || [],
        },
      ]);
    } catch (err) {
      setError(err.message || "Failed to get response");
    } finally {
      setLoading(false);
    }
  }

  function handleReset() {
    setThreadId(newThreadId());
    setError("");
    setMessages([
      {
        id: `welcome-${Date.now()}`,
        role: "assistant",
        content: "Started a new conversation. How can I help with HR policies or leave?",
        sources: [],
      },
    ]);
  }

  return (
    <section className="chat-layout card">
      <div className="chat-header">
        <div>
          <h2>HR Policy &amp; Leave Assistant</h2>
          <span className="muted small">Thread: {threadId.slice(0, 8)}</span>
        </div>
        <button type="button" className="btn btn-secondary" onClick={handleReset} disabled={loading}>
          New Chat
        </button>
      </div>

      <div className="message-list">
        {messages.map((msg) => (
          <MessageBubble key={msg.id} message={msg} />
        ))}
        {loading ? (
          <div className="message-row message-row-assistant">
            <div className="message-bubble bubble-assistant muted">Thinking...</div>
          </div>
        ) : null}
      </div>

      {error ? <div className="error-banner">{error}</div> : null}

      <form onSubmit={handleSubmit} className="chat-form">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about casual leave, remote work, or request leave..."
          disabled={loading}
        />
        <button type="submit" className="btn btn-primary" disabled={loading || !input.trim()}>
          Send
        </button>
      </form>
    </section>
  );
}
