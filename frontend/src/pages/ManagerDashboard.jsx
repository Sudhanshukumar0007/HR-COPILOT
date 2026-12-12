import { useEffect, useState } from "react";
import { decide, getPending } from "../api/client";

export default function ManagerDashboard({ onOpenChat }) {
  const [requests, setRequests] = useState([]);
  const [remarks, setRemarks] = useState({});
  const [loading, setLoading] = useState(true);
  const [savingId, setSavingId] = useState(null);
  const [error, setError] = useState("");

  async function loadRequests() {
    setError("");
    setLoading(true);
    try {
      const data = await getPending();
      setRequests(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "Failed to load pending requests");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadRequests();
  }, []);

  async function handleDecision(requestId, decision) {
    const remark = (remarks[requestId] || "").trim();
    if (decision === "reject" && !remark) {
      setError("Please enter a remark before rejecting a leave request.");
      return;
    }

    setError("");
    setSavingId(requestId);
    try {
      await decide(requestId, decision, remark);
      setRemarks((prev) => {
        const next = { ...prev };
        delete next[requestId];
        return next;
      });
      await loadRequests();
    } catch (err) {
      setError(err.message || `Failed to ${decision} request`);
    } finally {
      setSavingId(null);
    }
  }

  return (
    <section className="card stack">
      <div className="chat-header">
        <div>
          <h2>Manager Approvals</h2>
          <span className="muted small">Pending employee leave requests</span>
        </div>
        <div className="topbar-meta">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={loadRequests}
            disabled={loading || savingId !== null}
          >
            Refresh
          </button>
          <button type="button" className="btn btn-primary" onClick={onOpenChat}>
            Open Chat
          </button>
        </div>
      </div>

      {error ? <div className="error-banner">{error}</div> : null}

      {loading ? (
        <p className="muted">Loading pending requests...</p>
      ) : requests.length === 0 ? (
        <p className="muted">No pending leave requests right now.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Employee</th>
                <th>Leave Type</th>
                <th>Dates</th>
                <th>Days</th>
                <th>Reason</th>
                <th>Status</th>
                <th>Remark</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {requests.map((req) => {
                const isSaving = savingId === req.id;
                return (
                  <tr key={req.id}>
                    <td>
                      {req.employee_name} ({req.employee_username})
                    </td>
                    <td>{req.leave_type}</td>
                    <td>
                      {req.start_date} to {req.end_date}
                    </td>
                    <td>{req.days}</td>
                    <td>{req.reason || "—"}</td>
                    <td>{req.status}</td>
                    <td>
                      <input
                        type="text"
                        value={remarks[req.id] || ""}
                        onChange={(e) =>
                          setRemarks((prev) => ({ ...prev, [req.id]: e.target.value }))
                        }
                        placeholder="Required for reject"
                        disabled={savingId !== null}
                      />
                    </td>
                    <td>
                      <div className="confirm-actions">
                        <button
                          type="button"
                          className="btn btn-primary"
                          disabled={savingId !== null}
                          onClick={() => handleDecision(req.id, "approve")}
                        >
                          {isSaving ? "Saving..." : "Approve"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger"
                          disabled={savingId !== null}
                          onClick={() => handleDecision(req.id, "reject")}
                        >
                          Reject
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
