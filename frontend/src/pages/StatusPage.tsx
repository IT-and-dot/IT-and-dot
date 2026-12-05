import { useEffect, useState } from "react";

import { checkApi } from "../api/health";

type Status = "checking" | "ready" | "unavailable";

const messages: Record<Status, string> = {
  checking: "Проверяем подключение…",
  ready: "API доступен",
  unavailable: "Сервер API недоступен",
};

export function StatusPage() {
  const [status, setStatus] = useState<Status>("checking");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(5000)]);
    void checkApi(signal)
      .then((ready) => {
        if (!request.signal.aborted) setStatus(ready ? "ready" : "unavailable");
      })
      .catch(() => {
        if (!request.signal.aborted) setStatus("unavailable");
      });
    return () => request.abort();
  }, [attempt]);

  function retry() {
    setStatus("checking");
    setAttempt((value) => value + 1);
  }

  return (
    <main>
      <h1>Сборщик правок</h1>
      <section aria-labelledby="status-title">
        <h2 id="status-title">Подключение к серверу</h2>
        <p data-status={status} role="status">{messages[status]}</p>
        <button type="button" onClick={retry} disabled={status === "checking"}>
          Проверить снова
        </button>
      </section>
    </main>
  );
}
