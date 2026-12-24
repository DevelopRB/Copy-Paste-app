import { useCallback, useEffect, useState } from "react";
import { PageHeader, StatusPill } from "../components/StatusBadge";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { api, formatStamp } from "../services/api";
import type { Agent } from "../types";

export function AgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Agent[]>("/api/agents")
      .then((rows) => {
        setAgents(rows);
        setError("");
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useLiveRefresh(load);

  const online = agents.filter((agent) => agent.connection_status === "online").length;

  return (
    <div>
      <PageHeader
        title="Monitoring agents"
        subtitle="Each employee computer gets its own agent id and token. A heartbeat older than 90 seconds is shown as offline."
      />
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Stat label="Connected" value={online} />
        <Stat label="Disconnected" value={agents.length - online} />
        <Stat label="Folders reported" value={agents.reduce((sum, agent) => sum + agent.folder_count, 0)} />
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        {agents.map((agent) => (
          <article key={agent.id} className="card p-4">
            <div className="flex items-start justify-between">
              <div>
                <h2 className="text-lg font-semibold">{agent.computer_name}</h2>
                <p className="text-sm text-slate-500">{agent.windows_username}</p>
              </div>
              <StatusPill value={agent.connection_status} />
            </div>
            <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
              <Item label="Last heartbeat" value={formatStamp(agent.last_heartbeat_at)} />
              <Item label="Last sync" value={formatStamp(agent.last_sync_at)} />
              <Item label="Queue" value={String(agent.queue_depth)} />
              <Item label="Folders" value={String(agent.folder_count)} />
              <Item label="Version" value={agent.version || "—"} />
              <Item label="IP" value={agent.ip_address || "—"} />
            </dl>
            {agent.last_error && <p className="mt-3 text-sm text-rose-700">{agent.last_error}</p>}
          </article>
        ))}
        {agents.length === 0 && <p className="text-sm text-slate-500">No agents have registered yet.</p>}
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="card px-4 py-3">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
    </div>
  );
}

function Item({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}
