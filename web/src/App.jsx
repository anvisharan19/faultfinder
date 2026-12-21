import { useCallback, useEffect, useState } from "react";
import Chart from "./Chart.jsx";

const FAULTS = {
  database_down: "Database down",
  slow_payments: "Slow payments",
  bad_release: "Bad release",
  expired_key: "Expired key",
};
const CAUSES = {
  database: "Database problem",
  slow_dependency: "Slow outside service",
  code_bug: "Bug in the code",
  bad_credentials: "Bad credentials",
  unknown: "Not clear from the logs",
};
const percent = (v) => `${(v * 100).toFixed(v > 0 && v < 0.1 ? 1 : 0)}%`;
const ms = (v) => `${Math.round(v).toLocaleString()} ms`;
const time = (t) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

function steps(options) {
  return (max) => {
    const top = options.find((o) => o >= max) ?? max;
    return [0, top / 2, top];
  };
}

async function call(path, method = "GET", body) {
  const reply = await fetch(`/api/${path}`, {
    method, headers: body && { "Content-Type": "application/json" }, body: body && JSON.stringify(body),
  });
  if (!reply.ok) throw new Error((await reply.json().catch(() => ({}))).detail || `The server answered ${reply.status}`);
  return reply.status === 204 ? null : reply.json();
}

function Incident({ incident, onExplain }) {
  const [busy, setBusy] = useState(false);
  const open = !incident.resolved_at;
  const right = incident.cause === incident.real_cause;
  return (
    <li className="incident">
      <div className="incident-head">
        <span className={`state ${open ? "bad" : "good"}`}>{open ? "▲ Open" : "✓ Recovered"}</span>
        <h3>{incident.rule === "slow" ? `Responses slowed to ${ms(incident.value)}` : `${percent(incident.value)} of requests failed`}</h3>
        <p className="quiet">{incident.service}, {time(incident.opened_at)}{incident.resolved_at && ` to ${time(incident.resolved_at)}`}</p>
      </div>
      {incident.cause ? (
        <div className="diagnosis">
          <p className="cause">{CAUSES[incident.cause]} <span className="quiet">found by {incident.source === "ai" ? `AI (${incident.model})` : "simple rules"}</span></p>
          <p>{incident.summary}</p>
          <blockquote>{incident.evidence}</blockquote>
          <p><strong>Check first:</strong> {incident.next_step}</p>
          {incident.note && <p className="quiet">{incident.note}</p>}
          {incident.real_fault && (
            <p className={`verdict ${right ? "good" : "bad"}`}>
              {right ? "✓ Correct." : "✕ Wrong."} The fault switched on was “{FAULTS[incident.real_fault]}”.
            </p>
          )}
        </div>
      ) : (
        <button disabled={busy} onClick={async () => { setBusy(true); await onExplain(incident.id); setBusy(false); }}>
          {busy ? "Reading the logs…" : "Find the cause"}
        </button>
      )}
    </li>
  );
}

export default function App() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [services, incidents, score, drill] = await Promise.all(["services", "incidents", "score", "drill"].map((p) => call(p)));
      const name = services[0]?.service ?? incidents[0]?.service;
      const points = name ? await call(`series?service=${encodeURIComponent(name)}`) : [];
      setData({ service: services[0], name, points, incidents, score, drill });
      setError("");
    } catch (e) {
      setError(`Can't update right now: ${e.message}`);
    }
  }, []);

  useEffect(() => {
    let timer, stopped = false;
    (async function tick() {
      await load();
      if (!stopped) timer = setTimeout(tick, 3000);
    })();
    return () => { stopped = true; clearTimeout(timer); };
  }, [load]);

  async function act(...args) {
    setBusy(true);
    try { await call(...args); await load(); } catch (e) { setError(e.message); }
    setBusy(false);
  }

  if (!data) return <main><p>{error || "Loading…"}</p></main>;
  const { service, name, points, incidents, score, drill } = data;
  const openNow = incidents.filter((i) => !i.resolved_at && i.service === name);
  const mine = incidents.filter((i) => i.service === name);
  const surprise = () => Object.keys(FAULTS)[Math.floor(Math.random() * 4)];

  return (
    <main>
      <header>
        <h1>FaultFinder</h1>
        <p className="quiet">Watches an API, spots when it breaks and finds out why.</p>
      </header>
      {error && <p className="error" role="alert">{error}</p>}

      <section className="now" aria-label="Right now">
        <p className={`status ${!service ? "" : openNow.length ? "bad" : "good"}`}>
          {!service ? "Waiting for logs" : openNow.length ? `▲ ${name} has a problem` : `✓ ${name} is healthy`}
        </p>
        {service && <p className="quiet">Last minute: {service.requests.toLocaleString()} requests, {percent(service.errors / service.requests)} failed, 95% faster than {ms(service.p95)}</p>}
      </section>

      {drill.enabled && (
        <section className="bench">
          {drill.started_at ? (
            <>
              <h2>A fault is running since {time(drill.started_at)}</h2>
              <p>An incident opens once enough requests are affected. Find its cause, then repair the shop.</p>
              <button className="main" disabled={busy} onClick={() => act("drill", "DELETE")}>Repair the shop</button>
            </>
          ) : (
            <>
              <h2>Break the demo shop</h2>
              {drill.recovering && <p role="status">The shop is still recovering. This takes about a minute.</p>}
              <p>Choose a fault, or let FaultFinder pick one without telling you. The diagnosis never sees your choice.</p>
              <div className="buttons">
                <button className="main" disabled={busy || drill.recovering} onClick={() => act("drill", "POST", { fault: surprise() })}>Surprise me</button>
                {Object.entries(FAULTS).map(([id, label]) => (
                  <button key={id} disabled={busy || drill.recovering} onClick={() => act("drill", "POST", { fault: id })}>{label}</button>
                ))}
              </div>
            </>
          )}
        </section>
      )}

      <section className="charts" aria-label="Last ten minutes">
        <Chart title="Failed requests" points={points} field="error_rate" limit={0.05} limitName="Alert above" format={percent}
          ticksFor={steps([0.1, 0.2, 0.5, 1])} incidents={mine.filter((i) => i.rule === "error_rate")} />
        <Chart title="Response time, 95th percentile" points={points} field="p95" limit={500} limitName="Alert above" format={ms}
          ticksFor={steps([1000, 2000, 5000, 10000, 60000])} incidents={mine.filter((i) => i.rule === "slow")} />
        <details>
          <summary>Show the numbers</summary>
          <div className="scroll">
            <table>
              <thead><tr><th>Time</th><th>Requests</th><th>Failed</th><th>95th percentile</th></tr></thead>
              <tbody>{points.toReversed().map((p) => (
                <tr key={p.t}><td>{time(p.t)}</td><td>{p.requests}</td><td>{p.error_rate === null ? "none" : percent(p.error_rate)}</td><td>{p.p95 === null ? "none" : ms(p.p95)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </details>
      </section>

      <section>
        <div className="title-row">
          <h2>Incidents</h2>
          {score.length > 0 && <p className="quiet">Correct causes: {score.map((s) => `${s.source === "ai" ? "AI" : "simple rules"} ${s.correct} of ${s.total}`).join(", ")}</p>}
        </div>
        {incidents.length ? (
          <ul>{incidents.map((i) => <Incident key={i.id} incident={i} onExplain={(id) => act(`incidents/${id}/diagnosis`, "POST")} />)}</ul>
        ) : <p className="quiet">Nothing has gone wrong yet.</p>}
      </section>
    </main>
  );
}
