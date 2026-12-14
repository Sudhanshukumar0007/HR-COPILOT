import SourceList from "./SourceList";

export default function MessageBubble({ message }) {
  const isUser = message.role === "user";

  return (
    <div className={`message-row ${isUser ? "message-row-user" : "message-row-assistant"}`}>
      <div className={`message-bubble ${isUser ? "bubble-user" : "bubble-assistant"}`}>
        <div className="message-meta">{isUser ? "You" : "HR Copilot"}</div>
        <div className="message-text">{message.content}</div>
        {!isUser && message.verificationStatus ? (
          <div className={`verification-status verification-${message.verificationStatus}`}>
            {message.verificationStatus === "web_sourced" || message.verificationStatus === "web_sourced_partial" ? "Web-sourced (not company policy)" :
              message.verificationStatus === "grounded" ? "Verified against HR evidence" :
              message.verificationStatus === "partial" ? "Partially verified" :
                message.verificationStatus === "unsupported" ? "Could not verify from HR evidence" :
                  "Verification failed closed"}
          </div>
        ) : null}
        {!isUser && <SourceList sources={message.sources} />}
        {!isUser && message.trace?.length ? (
          <details className="activity-trace">
            <summary>Activity trace</summary>
            <ul>
              {message.trace.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}
            </ul>
          </details>
        ) : null}
      </div>
    </div>
  );
}
