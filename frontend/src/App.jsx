import { useEffect, useState } from "react";
import { getStoredAuth, health, saveStoredAuth } from "./api/client";
import Chat from "./pages/Chat";
import Login from "./pages/Login";

export default function App() {
  const [status, setStatus] = useState("checking");
  const [auth, setAuth] = useState(() => getStoredAuth());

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
  }

  function handleLogout() {
    saveStoredAuth(null);
    setAuth(null);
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

      {auth ? <Chat user={auth} /> : <Login onLogin={handleLogin} />}
    </div>
  );
}
