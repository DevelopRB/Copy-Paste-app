import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ChevronRight } from "lucide-react";
import { ActivityChart } from "../components/ActivityChart";
import { ActivityPill, Notice, PageHeader, StatusPill } from "../components/StatusBadge";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { api, formatDate, formatTime } from "../services/api";
import type { ActivityPoint, NasEventPage, NasHealth, NasLocation, NasSummary } from "../types";

function dayBounds(day: string): { from: string; to: string } {
  const start = new Date(`${day}T00:00:00`);
  const end = new Date(`${day}T23:59:59`);
  return { from: start.toISOString(), to: end.toISOString() };
}

function healthRows(health: NasHealth | null, choice: string) {
  const rows = health?.locations ?? [];
  if (choice === "connected") return rows.filter((location) => location.status === "connected");
  if (choice === "disconnected") return rows.filter((location) => location.status === "disconnected");
  if (choice === "all") return rows;
  return rows.filter((location) => location.id === choice);
}

function stamp(value: string | null | undefined): string {
  if (!value) return "—";
  return `${formatDate(value)} ${formatTime(value)}`;
}

function HealthItem({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-sm font-semibold">{value}</div>
    </div>
  );
}

function todayInput(): string {
  const now = new Date();
  const month = `${now.getMonth() + 1}`.padStart(2, "0");
  const date = `${now.getDate()}`.padStart(2, "0");
  return `${now.getFullYear()}-${month}-${date}`;
}

const FILE_EVENTS = new Set([
  "FILE_ADDED",
  "FILE_DELETED",
  "FILE_MODIFIED",
  "FILE_REPLACED",
  "FILE_RENAMED",
  "FILE_MOVED",
  "FOLDER_CREATED",
  "FOLDER_DELETED",
  "FOLDER_RENAMED",
  "FOLDER_MOVED",
]);

function eachDay(from: string, to: string): string[] {
  const days: string[] = [];
  const cursor = new Date(`${from}T00:00:00`);
  const end = new Date(`${to}T00:00:00`);
  while (cursor <= end && days.length < 31) {
    const month = `${cursor.getMonth() + 1}`.padStart(2, "0");
    const date = `${cursor.getDate()}`.padStart(2, "0");
    days.push(`${cursor.getFullYear()}-${month}-${date}`);
    cursor.setDate(cursor.getDate() + 1);
  }
  return days;
}

async function eventCount(activity: string, from: string, to: string): Promise<number> {
  const params = new URLSearchParams({
    activity,
    date_from: from,
    date_to: to,
    page: "1",
    page_size: "1",
  });
  const page = await api<NasEventPage>(`/api/nas/events?${params.toString()}`);
  return page.total;
}

export function DashboardPage() {
  const [day, setDay] = useState(todayInput());
  const [from, setFrom] = useState(todayInput());
  const [to, setTo] = useState(todayInput());
  const [summary, setSummary] = useState<NasSummary | null>(null);
  const [modified, setModified] = useState<number | null>(null);
  const [series, setSeries] = useState<ActivityPoint[]>([]);
  const [recent, setRecent] = useState<NasEventPage | null>(null);
  const [locations, setLocations] = useState<NasLocation[]>([]);
  const [health, setHealth] = useState<NasHealth | null>(null);
  const [healthNas, setHealthNas] = useState("all");
  const [healthOpen, setHealthOpen] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    const bounds = dayBounds(day);
    const days = eachDay(from, to);
    Promise.all([
      api<NasSummary>(`/api/nas/summary?date_from=${encodeURIComponent(bounds.from)}&date_to=${encodeURIComponent(bounds.to)}`),
      eventCount("FILE_MODIFIED", bounds.from, bounds.to),
      api<NasEventPage>(
        `/api/nas/events?page=1&page_size=100&sort=detected_at_desc&date_from=${encodeURIComponent(bounds.from)}&date_to=${encodeURIComponent(bounds.to)}`,
      ),
      api<NasLocation[]>("/api/nas"),
      api<NasHealth>("/api/nas/health"),
      Promise.all(
        days.map(async (item) => {
          const range = dayBounds(item);
          const [added, changed, deleted] = await Promise.all([
            eventCount("FILE_ADDED", range.from, range.to),
            eventCount("FILE_MODIFIED", range.from, range.to),
            eventCount("FILE_DELETED", range.from, range.to),
          ]);
          return { date: item, added, modified: changed, deleted };
        }),
      ),
    ])
      .then(([summaryBody, modifiedCount, recentBody, locationRows, healthBody, chart]) => {
        setSummary(summaryBody);
        setModified(modifiedCount);
        setRecent({
          ...recentBody,
          items: recentBody.items.filter((event) => FILE_EVENTS.has(event.event_type)).slice(0, 8),
        });
        setLocations(locationRows);
        setHealth(healthBody);
        setSeries(chart);
        setError("");
      })
      .catch((err: Error) => setError(err.message));
  }, [day, from, to]);

  useEffect(() => {
    load();
  }, [load]);

  useLiveRefresh(load);

  const cards = [
    ["NAS files", summary?.files.toLocaleString()],
    ["Added", summary?.files_added_today.toLocaleString()],
    ["Modified", modified?.toLocaleString()],
    ["Deleted", summary?.files_deleted_today.toLocaleString()],
    ["Connected", summary?.connected.toLocaleString()],
    ["Disconnected", summary?.disconnected.toLocaleString()],
  ];

  return (
    <div>
      <PageHeader
        title="Dashboard"
        subtitle="NAS file and folder activity updates on its own every few seconds. Counts use the moment the server noticed the change."
        action={
          <label className="text-sm text-slate-600">
            Day
            <input className="field ml-2" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
          </label>
        }
      />
      <Notice>
        A reconstructed NAS record means a later scan found the change. Its time is when the server noticed it, not a verified copy time.
      </Notice>
      {error && <p className="mb-4 text-sm text-rose-700">{error}</p>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        {cards.map(([label, value]) => (
          <div key={String(label)} className="card px-4 py-3">
            <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
            <div className="mt-2 text-2xl font-semibold">{value ?? "—"}</div>
          </div>
        ))}
      </div>

      <section className="card mt-4 p-4">
        <button
          className="flex w-full items-center justify-between gap-3 text-left"
          type="button"
          aria-expanded={healthOpen}
          onClick={() => setHealthOpen((open) => !open)}
        >
          <span className="flex items-center gap-2 font-semibold">
            {healthOpen ? <ChevronDown size={18} /> : <ChevronRight size={18} />}
            Monitoring health
          </span>
          <span className="text-sm text-slate-500">{health ? health.service_status : "—"}</span>
        </button>
        {healthOpen && (
          <div className="mt-4">
            <div className="mb-3 flex justify-end">
              <select className="field max-w-xs" value={healthNas} onChange={(event) => setHealthNas(event.target.value)} aria-label="Monitoring health NAS">
                <option value="all">All NAS</option>
                <option value="connected">Connected</option>
                <option value="disconnected">Disconnected</option>
                {(health?.locations ?? []).map((location) => (
                  <option key={location.id} value={location.id}>{location.name}</option>
                ))}
              </select>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <HealthItem label="Background service" value={health ? health.service_status : "—"} />
              <HealthItem label="Last heartbeat" value={stamp(health?.last_heartbeat_at)} />
              <HealthItem label="Last database write" value={stamp(health?.last_db_write_at)} />
              <HealthItem label="Pending event queue" value={health ? String(health.pending_queue_count) : "—"} />
              <HealthItem label="Connected NAS" value={health ? String(health.connected) : "—"} />
              <HealthItem label="Disconnected NAS" value={health ? String(health.disconnected) : "—"} />
              <HealthItem label="Monitoring mode" value={health ? health.monitoring_mode : "—"} />
              <HealthItem label="Last reconciliation" value={stamp(health?.last_reconciliation_at)} />
            </div>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="py-2 pr-4 font-semibold">NAS</th>
                    <th className="py-2 pr-4 font-semibold">Status</th>
                    <th className="py-2 font-semibold">Last successful scan</th>
                  </tr>
                </thead>
                <tbody>
                  {healthRows(health, healthNas).map((location) => (
                    <tr key={location.id} className="border-t border-line">
                      <td className="py-2 pr-4">{location.name}</td>
                      <td className="py-2 pr-4">{location.status}</td>
                      <td className="py-2">{stamp(location.last_success_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      <div className="mt-4 grid gap-4 xl:grid-cols-[2fr_1fr]">
        <section className="card p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold">Daily NAS activity</h2>
            <div className="flex gap-2">
              <input className="field" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
              <input className="field" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
            </div>
          </div>
          <ActivityChart series={series} />
        </section>
        <section className="card p-4">
          <h2 className="mb-3 font-semibold">NAS status</h2>
          <div className="mb-3 flex gap-6 text-sm">
            <div>
              <div className="text-slate-500">Connected</div>
              <div className="text-xl font-semibold">{summary?.connected ?? "—"}</div>
            </div>
            <div>
              <div className="text-slate-500">Disconnected</div>
              <div className="text-xl font-semibold">{summary?.disconnected ?? "—"}</div>
            </div>
          </div>
          <ul className="max-h-72 space-y-2 overflow-y-auto">
            {locations.map((location) => (
              <li key={location.id} className="flex items-center justify-between gap-3 text-sm">
                <span className="truncate">{location.name}</span>
                <StatusPill value={location.status} />
              </li>
            ))}
            {locations.length === 0 && <li className="text-sm text-slate-500">No NAS locations configured.</li>}
          </ul>
        </section>
      </div>

      <section className="card mt-4 overflow-hidden">
        <div className="flex items-center justify-between px-4 pt-4">
          <h2 className="font-semibold">Recent NAS activity</h2>
          <Link className="text-sm font-semibold text-pine hover:underline" to="/nas/activity">
            Open NAS activity
          </Link>
        </div>
        <div className="overflow-x-auto">
          <table className="mt-2 w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500">
              <tr>
                {["NAS", "File", "Path", "Activity", "Date", "Time"].map((heading) => (
                  <th key={heading} className="px-4 py-2 font-semibold">
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(recent?.items ?? []).map((event) => (
                <tr key={event.id} className="border-t border-line">
                  <td className="px-4 py-2 font-medium">{event.nas_name}</td>
                  <td className="px-4 py-2">
                    {event.node_id ? (
                      <Link className="text-pine hover:underline" to={`/nas/files/${event.node_id}`}>
                        {event.file_name}
                      </Link>
                    ) : (
                      event.file_name
                    )}
                  </td>
                  <td className="px-4 py-2 font-mono text-xs">{event.full_path || event.relative_path}</td>
                  <td className="px-4 py-2">
                    <ActivityPill value={event.event_type} />
                    {event.verification_status !== "observed" && <div className="mt-1 text-xs text-amber-800">Reconstructed</div>}
                  </td>
                  <td className="px-4 py-2">{formatDate(event.detected_at)}</td>
                  <td className="px-4 py-2">{formatTime(event.detected_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {recent && recent.items.length === 0 && <p className="px-4 py-6 text-sm text-slate-500">No NAS activity on this day.</p>}
        </div>
      </section>
    </div>
  );
}
