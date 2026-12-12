import { useEffect, useState } from "react";
import { health } from "./api/client";

export default function App() {
  const [status, setStatus] = useState("checking");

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

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", padding: "2rem" }}>
      <h1>Enterprise HR Copilot</h1>
      <p>
        Backend status:{" "}
        <strong data-testid="backend-status">{status}</strong>
      </p>
    </main>
  );
}
