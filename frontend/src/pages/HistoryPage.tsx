import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Notice, PageHeader, RecordPill, StatusPill } from "../components/StatusBadge";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { api, formatSize, formatStamp } from "../services/api";
import type { EventPage, History } from "../types";

export function HistoryPage() {
  const { fileId } = useParams();
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<EventPage | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  const [error, setError] = useState("");

  const loadHistory = useCallback(() => {
    if (!fileId) {
      setHistory(null);
      return;
    }
    api<History>(`/api/files/${fileId}/history`)
      .then((body) => {
        setHistory(body);
        setError("");
      })
      .catch((err: Error) => setError(err.message));
  }, [fileId]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  useLiveRefresh(loadHistory);

  async function search(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      setMatches(await api<EventPage>(`/api/events?search=${encodeURIComponent(query)}&page_size=20&sort=detected_at_desc`));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    }
  }

  return (
    <div>
      <PageHeader
        title="File history"
        subtitle="Each detection, completion, change, and deletion stays on the timeline. Replacing a file adds a record; it does not erase the previous one."
      />
      <form onSubmit={search} className="card mb-4 flex gap-2 p-4">
        <input className="field" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search a filename, ISBN, or SHA-256" />
        <button className="btn-primary">Search</button>
      </form>
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      {matches && (
        <div className="card mb-4 p-4">
          <h2 className="mb-2 font-semibold">Matching events</h2>
          <ul className="space-y-2 text-sm">
            {matches.items.map((item) => (
              <li key={item.id}>
                {item.file_id ? (
                  <Link className="font-medium text-pine hover:underline" to={`/history/${item.file_id}`}>
                    {item.file_name}
                  </Link>
                ) : (
                  item.file_name || "(monitoring)"
                )}
                <span className="text-slate-500"> · {item.printer_name || "No printer"} · {formatStamp(item.detected_at)}</span>
              </li>
            ))}
            {matches.items.length === 0 && <li className="text-slate-500">Nothing matched.</li>}
          </ul>
        </div>
      )}
      {history && (
        <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
          <section className="card p-4 text-sm">
            <h2 className="text-lg font-semibold">{history.file.file_name}</h2>
            <div className="mt-2">
              <StatusPill value={history.file.status} />
            </div>
            <dl className="mt-4 space-y-3">
              <Fact label="SHA-256" value={history.file.sha256 || "—"} mono />
              <Fact label="Size" value={formatSize(history.file.file_size)} />
              <Fact label="Printer" value={history.file.printer_name || "—"} />
              <Fact label="Folder" value={history.file.folder_path || "—"} />
              <Fact label="Path" value={history.file.current_path} />
              <Fact label="Computer" value={history.file.computer_name || "—"} />
              <Fact label="Employee" value={history.file.employee_username || "—"} />
            </dl>
          </section>
          <section className="card p-4">
            {history.timeline.some((item) => !item.monitoring_reliable) && (
              <Notice>
                At least one entry was reconstructed when monitoring resumed. That time is not proof of the original copy moment.
              </Notice>
            )}
            <ol className="space-y-4 border-l border-line pl-4">
              {history.timeline.map((item, index) => (
                <li key={`${item.event_id}-${index}`} className="relative">
                  <span className="absolute -left-[21px] top-1 h-2.5 w-2.5 rounded-full bg-pine" />
                  <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{formatStamp(item.occurred_at)}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-2">
                    <span className="font-semibold">{item.label}</span>
                    <RecordPill value={item.record_class} />
                  </div>
                  {item.sha256 && <div className="mt-1 break-all font-mono text-xs text-slate-500">{item.sha256}</div>}
                  {item.notes && <p className="mt-1 text-sm text-slate-600">{item.notes}</p>}
                  {item.upload_delay_seconds != null && item.upload_delay_seconds > 120 && (
                    <p className="mt-1 text-sm text-slate-600">
                      The server received this {Math.round(item.upload_delay_seconds)} seconds after the agent recorded it.
                    </p>
                  )}
                </li>
              ))}
            </ol>
          </section>
        </div>
      )}
    </div>
  );
}

function Fact({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className={`mt-0.5 break-all ${mono ? "font-mono text-xs" : ""}`}>{value}</dd>
    </div>
  );
}
