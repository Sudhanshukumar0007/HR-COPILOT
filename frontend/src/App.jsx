import { useEffect, useState } from "react";
import { getStoredAuth, health, saveStoredAuth } from "./api/client";
import Chat from "./pages/Chat";
import Login from "./pages/Login";
import ManagerDashboard from "./pages/ManagerDashboard";

export default function App() {
  const [status, setStatus] = useState("checking");
  const [auth, setAuth] = useState(() => getStoredAuth());
  const [view, setView] = useState(() =>
    getStoredAuth()?.role === "manager" ? "manager" : "chat"
  );

  useEffect(() => {
    let active = true;
    health()
      .then((data) => {
        if (active) {
          setStatus(data?.status === "ok" ? "online" : "offline");
        }
      })
      .catch(() => {
        if (active) {
          setStatus("offline");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  function handleLogin(data) {
    saveStoredAuth(data);
    setAuth(data);
    setView(data?.role === "manager" ? "manager" : "chat");
  }

  function handleLogout() {
    saveStoredAuth(null);
    setAuth(null);
    setView("chat");
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <h1 className="topbar-title">Enterprise HR Copilot</h1>
        <div className="topbar-meta">
          <span
            className={`status-pill ${status === "online" ? "status-online" : status === "offline" ? "status-offline" : ""}`}
            data-testid="backend-status"
          >
            Backend: {status}
          </span>
          {auth ? (
            <>
              <span className="muted small">
                {auth.username} ({auth.role})
              </span>
              <button type="button" className="btn btn-secondary" onClick={handleLogout}>
                Logout
              </button>
            </>
          ) : null}
        </div>
      </header>

      {!auth ? (
        <Login onLogin={handleLogin} />
      ) : auth.role === "manager" && view === "manager" ? (
        <ManagerDashboard currentUser={auth} onOpenChat={() => setView("chat")} />
      ) : (
        <>
          {auth.notifications?.length ? (
            <div className="notification-banner">
              {auth.notifications.map((item) => (
                <div key={item.id}>
                  Leave request #{item.id} ({item.leave_type}, {item.start_date} to {item.end_date}) was {item.status}.
                  {item.manager_remark ? ` Manager remark: ${item.manager_remark}` : ""}
                </div>
              ))}
            </div>
          ) : null}
          <Chat user={auth} onOpenManager={() => setView("manager")} />
        </>
      )}
    </div>
  );
}
