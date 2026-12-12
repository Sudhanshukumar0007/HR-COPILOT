import { useEffect, useState } from "react";
import {
  addEmployee,
  deactivateEmployee,
  decide,
  getPending,
  listEmployees,
  resetEmployeePassword,
  setEmployeeBalances,
} from "../api/client";

export default function ManagerDashboard({ currentUser, onOpenChat }) {
  const [tab, setTab] = useState("requests");
  const [requests, setRequests] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [remarks, setRemarks] = useState({});
  const [loading, setLoading] = useState(true);
  const [savingId, setSavingId] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Add Employee form
  const [newEmp, setNewEmp] = useState({
    username: "",
    full_name: "",
    password: "",
    role: "employee",
    casual: 12,
    sick: 10,
    annual: 15,
  });
  const [adding, setAdding] = useState(false);

  // Deactivate confirmation state
  const [confirmDeactivateId, setConfirmDeactivateId] = useState(null);

  // Reset password state
  const [resetTargetId, setResetTargetId] = useState(null);
  const [resetPw, setResetPw] = useState("");

  // Edit balances state
  const [balanceTargetId, setBalanceTargetId] = useState(null);
  const [balanceForm, setBalanceForm] = useState({ casual: 12, sick: 10, annual: 15 });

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

  async function loadEmployees() {
    setError("");
    setLoading(true);
    try {
      const data = await listEmployees();
      setEmployees(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "Failed to load employees");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (tab === "requests") {
      loadRequests();
    } else {
      loadEmployees();
    }
  }, [tab]);

  async function handleDecision(requestId, decision) {
    const remark = (remarks[requestId] || "").trim();
    if (decision === "reject" && !remark) {
      setError("Please enter a remark before rejecting a leave request.");
      return;
    }

    setError("");
    setNotice("");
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

  async function handleAddEmployee(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    setAdding(true);
    try {
      const created = await addEmployee({
        ...newEmp,
        casual: Number(newEmp.casual),
        sick: Number(newEmp.sick),
        annual: Number(newEmp.annual),
      });
      setNewEmp({
        username: "",
        full_name: "",
        password: "",
        role: "employee",
        casual: 12,
        sick: 10,
        annual: 15,
      });
      setNotice(`Added ${created.username} (${created.role}).`);
      await loadEmployees();
    } catch (err) {
      setError(err.message || "Failed to add employee");
    } finally {
      setAdding(false);
    }
  }

  async function handleDeactivate(userId) {
    setError("");
    setNotice("");
    setSavingId(userId);
    try {
      const res = await deactivateEmployee(userId);
      setConfirmDeactivateId(null);
      setNotice(`Deactivated ${res.username}.`);
      await loadEmployees();
    } catch (err) {
      setError(err.message || "Failed to deactivate employee");
    } finally {
      setSavingId(null);
    }
  }

  async function handleResetPassword(event, userId) {
    event.preventDefault();
    setError("");
    setNotice("");
    setSavingId(userId);
    try {
      await resetEmployeePassword(userId, resetPw);
      setResetTargetId(null);
      setResetPw("");
      setNotice("Password updated.");
    } catch (err) {
      setError(err.message || "Failed to reset password");
    } finally {
      setSavingId(null);
    }
  }

  async function handleSaveBalances(event, userId) {
    event.preventDefault();
    setError("");
    setNotice("");
    setSavingId(userId);
    try {
      await setEmployeeBalances(userId, {
        casual: Number(balanceForm.casual),
        sick: Number(balanceForm.sick),
        annual: Number(balanceForm.annual),
      });
      setBalanceTargetId(null);
      setNotice("Leave balances updated.");
      await loadEmployees();
    } catch (err) {
      setError(err.message || "Failed to update balances");
    } finally {
      setSavingId(null);
    }
  }

  return (
    <section className="card stack">
      <div className="chat-header">
        <div>
          <h2>Manager Controls</h2>
          <span className="muted small">
            {tab === "requests" ? "Pending employee leave requests" : "Manage employee accounts and balances"}
          </span>
        </div>
        <div className="topbar-meta">
          <button
            type="button"
            className={`btn ${tab === "requests" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setTab("requests")}
          >
            Pending Requests
          </button>
          <button
            type="button"
            className={`btn ${tab === "employees" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setTab("employees")}
          >
            Employees
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => (tab === "requests" ? loadRequests() : loadEmployees())}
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
      {notice ? <div className="status-pill status-online">{notice}</div> : null}

      {tab === "requests" ? (
        loading ? (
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
                  <th>Review assistant</th>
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
                        <div className="review-panel">
                          <strong>Review assistant</strong>
                          <span>Balance: {req.employee_balance ?? "unknown"} day(s)</span>
                          <span>{req.team_overlap?.length ? `Team overlap: ${req.team_overlap.join(", ")}` : "No team overlap found"}</span>
                          <span>{req.suggestion || "No suggestion"}</span>
                        </div>
                      </td>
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
        )
      ) : (
        <div className="stack">
          <form onSubmit={handleAddEmployee} className="confirm-card stack">
            <strong>Add Employee</strong>
            <div className="grid-form">
              <label className="field">
                <span>Username</span>
                <input
                  type="text"
                  value={newEmp.username}
                  onChange={(e) => setNewEmp({ ...newEmp, username: e.target.value })}
                  minLength={2}
                  required
                />
              </label>
              <label className="field">
                <span>Full Name</span>
                <input
                  type="text"
                  value={newEmp.full_name}
                  onChange={(e) => setNewEmp({ ...newEmp, full_name: e.target.value })}
                  required
                />
              </label>
              <label className="field">
                <span>Password</span>
                <input
                  type="password"
                  value={newEmp.password}
                  onChange={(e) => setNewEmp({ ...newEmp, password: e.target.value })}
                  minLength={6}
                  required
                />
              </label>
              <label className="field">
                <span>Role</span>
                <select
                  value={newEmp.role}
                  onChange={(e) => setNewEmp({ ...newEmp, role: e.target.value })}
                >
                  <option value="employee">employee</option>
                  <option value="manager">manager</option>
                </select>
              </label>
              <label className="field">
                <span>Casual</span>
                <input
                  type="number"
                  min={0}
                  value={newEmp.casual}
                  onChange={(e) => setNewEmp({ ...newEmp, casual: e.target.value })}
                  required
                />
              </label>
              <label className="field">
                <span>Sick</span>
                <input
                  type="number"
                  min={0}
                  value={newEmp.sick}
                  onChange={(e) => setNewEmp({ ...newEmp, sick: e.target.value })}
                  required
                />
              </label>
              <label className="field">
                <span>Annual</span>
                <input
                  type="number"
                  min={0}
                  value={newEmp.annual}
                  onChange={(e) => setNewEmp({ ...newEmp, annual: e.target.value })}
                  required
                />
              </label>
            </div>
            <div>
              <button type="submit" className="btn btn-primary" disabled={adding}>
                {adding ? "Adding..." : "Add Employee"}
              </button>
            </div>
          </form>

          {loading ? (
            <p className="muted">Loading employees...</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th>Balances (C / S / A)</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {employees.map((emp) => {
                    const isSelf = emp.username === currentUser?.username;
                    return (
                      <tr key={emp.id}>
                        <td>
                          {emp.full_name} ({emp.username})
                        </td>
                        <td>{emp.role}</td>
                        <td>{emp.is_active ? "Active" : "Deactivated"}</td>
                        <td>
                          {emp.balances?.casual ?? 0} / {emp.balances?.sick ?? 0} /{" "}
                          {emp.balances?.annual ?? 0}
                        </td>
                        <td className="stack">
                          <div className="confirm-actions">
                            {emp.is_active && !isSelf ? (
                              confirmDeactivateId === emp.id ? (
                                <>
                                  <button
                                    type="button"
                                    className="btn btn-danger"
                                    disabled={savingId !== null}
                                    onClick={() => handleDeactivate(emp.id)}
                                  >
                                    Confirm Deactivate
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-secondary"
                                    onClick={() => setConfirmDeactivateId(null)}
                                  >
                                    Cancel
                                  </button>
                                </>
                              ) : (
                                <button
                                  type="button"
                                  className="btn btn-danger"
                                  disabled={savingId !== null}
                                  onClick={() => setConfirmDeactivateId(emp.id)}
                                >
                                  Deactivate
                                </button>
                              )
                            ) : null}
                            <button
                              type="button"
                              className="btn btn-secondary"
                              disabled={savingId !== null}
                              onClick={() => {
                                setResetTargetId(resetTargetId === emp.id ? null : emp.id);
                                setResetPw("");
                              }}
                            >
                              Reset Password
                            </button>
                            <button
                              type="button"
                              className="btn btn-secondary"
                              disabled={savingId !== null}
                              onClick={() => {
                                setBalanceTargetId(balanceTargetId === emp.id ? null : emp.id);
                                setBalanceForm({
                                  casual: emp.balances?.casual ?? 0,
                                  sick: emp.balances?.sick ?? 0,
                                  annual: emp.balances?.annual ?? 0,
                                });
                              }}
                            >
                              Edit Balances
                            </button>
                          </div>

                          {resetTargetId === emp.id ? (
                            <form
                              onSubmit={(e) => handleResetPassword(e, emp.id)}
                              className="confirm-actions"
                            >
                              <input
                                type="password"
                                placeholder="New password (min 6)"
                                value={resetPw}
                                onChange={(e) => setResetPw(e.target.value)}
                                minLength={6}
                                required
                              />
                              <button type="submit" className="btn btn-primary">
                                Save
                              </button>
                            </form>
                          ) : null}

                          {balanceTargetId === emp.id ? (
                            <form
                              onSubmit={(e) => handleSaveBalances(e, emp.id)}
                              className="confirm-actions"
                            >
                              <input
                                type="number"
                                min={0}
                                value={balanceForm.casual}
                                onChange={(e) =>
                                  setBalanceForm({ ...balanceForm, casual: e.target.value })
                                }
                                title="Casual"
                                required
                              />
                              <input
                                type="number"
                                min={0}
                                value={balanceForm.sick}
                                onChange={(e) =>
                                  setBalanceForm({ ...balanceForm, sick: e.target.value })
                                }
                                title="Sick"
                                required
                              />
                              <input
                                type="number"
                                min={0}
                                value={balanceForm.annual}
                                onChange={(e) =>
                                  setBalanceForm({ ...balanceForm, annual: e.target.value })
                                }
                                title="Annual"
                                required
                              />
                              <button type="submit" className="btn btn-primary">
                                Save
                              </button>
                            </form>
                          ) : null}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
