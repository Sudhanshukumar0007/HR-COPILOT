import { useState } from "react";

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

  return (
    <div className="confirm-card" data-testid="confirm-card">
      <div>
        <strong>Confirm Leave Request</strong>
      </div>
      <div className="small">
        <div>
          <strong>Type:</strong> {action.leave_type}
        </div>
        <div>
          <strong>Dates:</strong> {action.start_date} to {action.end_date}
        </div>
        <div>
          <strong>Days:</strong> {action.days}
        </div>
        <div>
          <strong>Remaining balance:</strong> {action.remaining_balance} day(s)
        </div>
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
