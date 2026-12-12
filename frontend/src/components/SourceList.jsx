export default function SourceList({ sources }) {
  if (!sources || sources.length === 0) {
    return null;
  }

  return (
    <div className="sources">
      <div className="sources-label">Sources</div>
      <ul className="sources-list">
        {sources.map((item, idx) => (
          <li key={`${item.source}-${item.section}-${idx}`} className="source-chip">
            <span className="source-file">{item.source}</span>
            {item.section ? <span className="source-section"> — {item.section}</span> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}
