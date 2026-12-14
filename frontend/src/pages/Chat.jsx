import { useState } from "react";
import { addEmployee, confirmAction, sendMessage, submitForm } from "../api/client";
import ActionForm from "../components/ActionForm";
import ConfirmCard from "../components/ConfirmCard";
import MessageBubble from "../components/MessageBubble";

function newThreadId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return `thread-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export default function Chat({ user, onOpenManager }) {
  const [threadId, setThreadId] = useState(newThreadId);
  const [messages, setMessages] = useState([
    {
      id: "welcome",
      role: "assistant",
      content: `Hi ${user?.full_name || user?.username || "there"}! Ask me about HR policies, leave balances, or requesting leave.`,
      sources: [],
    },
  ]);
  const [pendingAction, setPendingAction] = useState(null);
  const [activeUi, setActiveUi] = useState(null);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || loading || pendingAction) return;

    setError("");
    // Sending a new chat message while a form is open cancels the form (Step 7.7).
    setActiveUi(null);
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
          trace: response.trace || [],
           verificationStatus: response.verification_status || null,
           answerSource: response.answer_source || null,
        },
      ]);
      setPendingAction(response.pending_action || null);
      setActiveUi(response.ui || null);
    } catch (err) {
      setError(err.message || "Failed to get response");
    } finally {
      setLoading(false);
    }
  }

  async function handleFormSubmit(values) {
    if (loading || !activeUi) return;
    setError("");
    setLoading(true);
    try {
      if (activeUi.direct_submit && activeUi.action === "add_employee") {
        // Step 8.6: Post directly to REST endpoint so password never enters chat/checkpointer/LLM.
        const created = await addEmployee({
          username: values.username,
          full_name: values.full_name,
          password: values.password,
          role: values.role || "employee",
          casual: Number(values.casual ?? 12),
          sick: Number(values.sick ?? 10),
          annual: Number(values.annual ?? 15),
        });
        await submitForm(threadId, "add_employee", {}, true);
        setActiveUi(null);
        setPendingAction(null);
        setMessages((prev) => [
          ...prev,
          {
            id: `emp-${Date.now()}`,
            role: "assistant",
            content: `Employee "${created.username}" (${created.role}) created with initial leave balances.`,
            sources: [],
          },
        ]);
        return;
      }

      const response = await submitForm(threadId, activeUi.action, values, false);
      setActiveUi(response.ui || null);
      setPendingAction(response.pending_action || null);
      if (!response.ui) {
        setMessages((prev) => [
          ...prev,
          {
            id: `f-${Date.now()}`,
            role: "assistant",
            content: response.answer,
            sources: response.sources || [],
            trace: response.trace || [],
            verificationStatus: response.verification_status || null,
            answerSource: response.answer_source || null,
          },
        ]);
      }
    } catch (err) {
      setError(err.message || "Failed to submit form");
    } finally {
      setLoading(false);
    }
  }

  async function handleFormCancel() {
    if (loading || !activeUi) return;
    setError("");
    setLoading(true);
    try {
      const response = await submitForm(threadId, activeUi.action, {}, true);
      setActiveUi(null);
      setPendingAction(null);
      setMessages((prev) => [
        ...prev,
        {
          id: `fc-${Date.now()}`,
          role: "assistant",
          content: response.answer,
          sources: [],
        },
      ]);
    } catch (err) {
      setError(err.message || "Failed to cancel form");
    } finally {
      setLoading(false);
    }
  }

  async function handleDecision(approved) {
    if (loading || !pendingAction) return;
    setError("");
    setLoading(true);
    try {
      const response = await confirmAction(threadId, approved);
      setPendingAction(response.pending_action || null);
      setActiveUi(response.ui || null);
      setMessages((prev) => [
        ...prev,
        {
          id: `c-${Date.now()}`,
          role: "assistant",
          content: response.answer,
          sources: response.sources || [],
          trace: response.trace || [],
           verificationStatus: response.verification_status || null,
           answerSource: response.answer_source || null,
        },
      ]);
    } catch (err) {
      setError(err.message || "Failed to process confirmation");
    } finally {
      setLoading(false);
    }
  }

  function handleReset() {
    setThreadId(newThreadId());
    setPendingAction(null);
    setActiveUi(null);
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
        <div className="topbar-meta">
          {user?.role === "manager" && onOpenManager ? (
            <button type="button" className="btn btn-secondary" onClick={onOpenManager}>
              Manager Dashboard
            </button>
          ) : null}
          <button type="button" className="btn btn-secondary" onClick={handleReset} disabled={loading}>
            New Chat
          </button>
        </div>
      </div>

      <div className="message-list">
        {messages.map((msg) => (
          <MessageBubble key={msg.id} message={msg} />
        ))}
        {activeUi?.type === "form" ? (
          <ActionForm
            ui={activeUi}
            disabled={loading}
            onSubmit={handleFormSubmit}
            onCancel={handleFormCancel}
          />
        ) : null}
        {pendingAction ? (
          <ConfirmCard
            action={pendingAction}
            disabled={loading}
            onConfirm={() => handleDecision(true)}
            onCancel={() => handleDecision(false)}
          />
        ) : null}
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
          placeholder={
            pendingAction
              ? "Please Confirm or Cancel the pending request above..."
              : activeUi
              ? "Complete the form above, or type a new message to cancel it..."
              : "Ask about casual leave, remote work, or request leave..."
          }
          disabled={loading || Boolean(pendingAction)}
        />
        <button
          type="submit"
          className="btn btn-primary"
          disabled={loading || Boolean(pendingAction) || !input.trim()}
        >
          Send
        </button>
      </form>
    </section>
  );
}
