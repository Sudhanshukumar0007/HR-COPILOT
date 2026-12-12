import { useState } from "react";

function formatWithDay(isoDate) {
  if (!isoDate) return "";
  const parsed = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return isoDate;
  return `${isoDate} (${parsed.toLocaleDateString("en-US", { weekday: "short" })})`;
}

export default function ConfirmCard({ action, onConfirm, onCancel, disabled = false }) {
  const [submitted, setSubmitted] = useState(false);

  if (!action) {
    return null;
  }

  const isDisabled = disabled || submitted;

  function handleDecision(approved) {
    if (isDisabled) return;
    setSubmitted(true);
    if (approved) {
      onConfirm();
    } else {
      onCancel();
    }
  }

  const title =
    action.type === "cancel_leave"
      ? "Confirm Leave Cancellation"
      : action.type === "create_hr_ticket"
      ? "Confirm HR Ticket"
      : action.type === "decide_leave"
      ? `Confirm Leave ${action.decision === "reject" ? "Rejection" : "Approval"}`
      : action.type === "deactivate_employee"
      ? "Confirm Account Deactivation"
      : "Confirm Leave Request";

  return (
    <div className="confirm-card" data-testid="confirm-card">
      <div>
        <strong>{title}</strong>
      </div>
      <div className="small">
        {action.type === "create_hr_ticket" ? (
          <>
            <div>
              <strong>Subject:</strong> {action.subject}
            </div>
            <div>
              <strong>Description:</strong> {action.description}
            </div>
          </>
        ) : action.type === "deactivate_employee" ? (
          <>
            <div>
              <strong>Username:</strong> {action.username}
            </div>
            <div>
              <strong>Name:</strong> {action.full_name}
            </div>
            <div>
              <strong>Role:</strong> {action.role}
            </div>
          </>
        ) : (
          <>
            {action.request_id ? (
              <div>
                <strong>Request #:</strong> {action.request_id}
              </div>
            ) : null}
            {action.employee_username ? (
              <div>
                <strong>Employee:</strong> {action.employee_name} ({action.employee_username})
              </div>
            ) : null}
            <div>
              <strong>Type:</strong> {action.leave_type}
            </div>
            <div>
              <strong>Dates:</strong> {formatWithDay(action.start_date)} to{" "}
              {formatWithDay(action.end_date)}
            </div>
            <div>
              <strong>Working days:</strong> {action.days}
            </div>
            {action.remaining_balance !== undefined ? (
              <div>
                <strong>Remaining balance:</strong> {action.remaining_balance} day(s)
              </div>
            ) : null}
            {action.reason ? (
              <div>
                <strong>Reason:</strong> {action.reason}
              </div>
            ) : null}
            {action.remark ? (
              <div>
                <strong>Manager remark:</strong> {action.remark}
              </div>
            ) : null}
          </>
        )}
      </div>
      <div className="confirm-actions">
        <button
          type="button"
          className="btn btn-primary"
          disabled={isDisabled}
          onClick={() => handleDecision(true)}
        >
          Confirm
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={isDisabled}
          onClick={() => handleDecision(false)}
        >
          Cancel
        </button>
      </div>
    </div>
  );
}
