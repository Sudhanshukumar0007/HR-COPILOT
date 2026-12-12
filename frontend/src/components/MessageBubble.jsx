import SourceList from "./SourceList";

export default function MessageBubble({ message }) {
  const isUser = message.role === "user";

  return (
    <div className={`message-row ${isUser ? "message-row-user" : "message-row-assistant"}`}>
      <div className={`message-bubble ${isUser ? "bubble-user" : "bubble-assistant"}`}>
        <div className="message-meta">{isUser ? "You" : "HR Copilot"}</div>
        <div className="message-text">{message.content}</div>
        {!isUser && <SourceList sources={message.sources} />}
      </div>
    </div>
  );
}
