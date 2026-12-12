import { useEffect, useState } from "react";

export default function ActionForm({ ui, onSubmit, onCancel, disabled = false }) {
  const [values, setValues] = useState({});

  useEffect(() => {
    if (!ui) return;
    const initial = {};
    for (const field of ui.fields || []) {
      const pre = ui.prefill?.[field.name];
      initial[field.name] = pre ?? "";
    }
    setValues(initial);
  }, [ui]);

  if (!ui || ui.type !== "form") {
    return null;
  }

  function handleChange(name, value) {
    setValues((prev) => ({ ...prev, [name]: value }));
  }

  function handleSubmit(event) {
    event.preventDefault();
    if (disabled) return;
    onSubmit(values);
  }

  return (
    <form className="confirm-card action-form" onSubmit={handleSubmit} data-testid="action-form">
      <div>
        <strong>{ui.title || "Complete Request Details"}</strong>
      </div>
      {ui.error ? <div className="error-banner">{ui.error}</div> : null}

      <div className="stack">
        {(ui.fields || []).map((field) => {
          const val = values[field.name] ?? "";
          return (
            <label key={field.name} className="field">
              <span>{field.label || field.name}</span>
              {field.type === "select" ? (
                <select
                  value={val}
                  onChange={(e) => handleChange(field.name, e.target.value)}
                  required={Boolean(field.required)}
                  disabled={disabled}
                >
                  <option value="">Select {field.label || field.name}</option>
                  {(field.options || []).map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type={field.type || "text"}
                  value={val}
                  onChange={(e) => handleChange(field.name, e.target.value)}
                  required={Boolean(field.required)}
                  minLength={field.minLength}
                  maxLength={field.maxLength}
                  disabled={disabled}
                />
              )}
            </label>
          );
        })}
      </div>

      <div className="confirm-actions">
        <button type="submit" className="btn btn-primary" disabled={disabled}>
          Submit
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={disabled}
          onClick={onCancel}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
