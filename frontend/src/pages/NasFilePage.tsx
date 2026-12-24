import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { NasTabs } from "../components/NasTabs";
import { PageHeader, StatusPill } from "../components/StatusBadge";
import { api, formatSize, formatStamp } from "../services/api";
import type { NasFileHistory } from "../types";

export function NasFilePage() {
  const { nodeId } = useParams();
  const [history, setHistory] = useState<NasFileHistory | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!nodeId) return;
    api<NasFileHistory>(`/api/nas/nodes/${nodeId}`)
      .then(setHistory)
      .catch((err: Error) => setError(err.message));
  }, [nodeId]);

  const node = history?.node;
  return (
    <div>
      <PageHeader
        title={node?.name || "File history"}
        subtitle="History stays after the file is deleted. A reconstructed line means the scanner noticed the change later. It is not a verified arrival time."
      />
      <NasTabs />
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      {history && node && (
        <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
          <section className="card p-4 text-sm">
            <p><span className="text-slate-500">NAS</span><br />{history.nas_name}</p>
            <p className="mt-3"><span className="text-slate-500">Path</span><br />{history.ancestors.map((item) => item.name).concat(node.name).join(" / ")}</p>
            <p className="mt-3 font-mono text-xs">{node.full_path}</p>
            <p className="mt-3"><span className="text-slate-500">Size</span><br />{formatSize(node.size)}</p>
            <p className="mt-3"><span className="text-slate-500">First detected</span><br />{formatStamp(node.first_seen_at)}</p>
            <p className="mt-3"><span className="text-slate-500">Last seen</span><br />{formatStamp(node.last_seen_at)}</p>
            <p className="mt-3"><span className="text-slate-500">Availability</span><br /><StatusPill value={node.available ? "available" : node.status} /></p>
            <p className="mt-3 break-all"><span className="text-slate-500">SHA-256</span><br />{node.sha256 || "—"}</p>
            <Link className="mt-4 inline-block text-pine" to="/nas/explore">Back to explorer</Link>
          </section>
          <section className="card p-4">
            <ol className="space-y-4">
              {history.timeline.map((item, index) => (
                <li key={`${item.at}-${index}`} className="border-l-2 border-pine pl-4">
                  <div className="text-sm font-semibold">{formatStamp(item.at)}</div>
                  <div className="text-sm">{item.text}</div>
                  {item.reconstructed && <div className="text-xs text-amber-800">Reconstructed from a scan</div>}
                </li>
              ))}
              {history.timeline.length === 0 && <li className="text-sm text-slate-500">This file was part of the baseline, so it has no arrival event.</li>}
            </ol>
          </section>
        </div>
      )}
    </div>
  );
}
