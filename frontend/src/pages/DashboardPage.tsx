import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ActivityChart } from "../components/ActivityChart";
import { ActivityPill, Notice, PageHeader, RecordPill, StatusPill } from "../components/StatusBadge";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { api, formatDate, formatTime, timezoneOffsetMinutes } from "../services/api";
import type { Agent, DashboardActivity, EventPage, Summary } from "../types";

function dayBounds(day: string): { from: string; to: string } {
  const start = new Date(`${day}T00:00:00`);
  const end = new Date(`${day}T23:59:59`);
  return { from: start.toISOString(), to: end.toISOString() };
}

function todayInput(): string {
  const now = new Date();
  const month = `${now.getMonth() + 1}`.padStart(2, "0");
  const date = `${now.getDate()}`.padStart(2, "0");
  return `${now.getFullYear()}-${month}-${date}`;
}

export function DashboardPage() {
  const [day, setDay] = useState(todayInput());
  const [from, setFrom] = useState(todayInput());
  const [to, setTo] = useState(todayInput());
  const [summary, setSummary] = useState<Summary | null>(null);
  const [activity, setActivity] = useState<DashboardActivity | null>(null);
  const [recent, setRecent] = useState<EventPage | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    const bounds = dayBounds(day);
    const chartStart = dayBounds(from).from;
    const chartEnd = dayBounds(to).to;
    Promise.all([
      api<Summary>(`/api/dashboard/summary?date_from=${encodeURIComponent(bounds.from)}&date_to=${encodeURIComponent(bounds.to)}`),
      api<DashboardActivity>(
        `/api/dashboard/activity?date_from=${encodeURIComponent(chartStart)}&date_to=${encodeURIComponent(chartEnd)}&tz_offset_minutes=${timezoneOffsetMinutes()}`,
      ),
      api<EventPage>(`/api/events?page=1&page_size=8&sort=detected_at_desc&date_from=${encodeURIComponent(bounds.from)}&date_to=${encodeURIComponent(bounds.to)}`),
    ])
      .then(([summaryBody, activityBody, recentBody]) => {
        setSummary(summaryBody);
        setActivity(activityBody);
        setRecent(recentBody);
        setError("");
      })
      .catch((err: Error) => setError(err.message));
  }, [day, from, to]);

  useEffect(() => {
    load();
  }, [load]);

  useLiveRefresh(load);

  const cards = [
    ["Total files", summary?.total_files],
    ["Added", summary?.files_added],
    ["Modified", summary?.files_modified],
    ["Deleted", summary?.files_deleted],
    ["Active agents", summary?.active_agents],
    ["Monitored folders", summary?.monitored_folders],
  ];

  return (
    <div>
      <PageHeader
        title="Dashboard"
        subtitle="Today’s file movement updates on its own every few seconds. Counts use the moment each monitoring agent observed the file."
        action={
          <label className="text-sm text-slate-600">
            Day
            <input className="field ml-2" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
          </label>
        }
      />
      <Notice>
        An observed record is the agent’s own clock at detection. A reconciled record only means the file was present when
        monitoring resumed. It does not prove the original copy time.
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

      <div className="mt-4 grid gap-4 xl:grid-cols-[2fr_1fr]">
        <section className="card p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold">Daily activity</h2>
            <div className="flex gap-2">
              <input className="field" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
              <input className="field" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
            </div>
          </div>
          {activity && <ActivityChart series={activity.series} />}
        </section>
        <section className="card p-4">
          <h2 className="mb-3 font-semibold">Agent health</h2>
          <div className="mb-3 flex gap-6 text-sm">
            <div>
              <div className="text-slate-500">Connected</div>
              <div className="text-xl font-semibold">{activity?.agents.connected ?? "—"}</div>
            </div>
            <div>
              <div className="text-slate-500">Disconnected</div>
              <div className="text-xl font-semibold">{activity?.agents.disconnected ?? "—"}</div>
            </div>
          </div>
          <ul className="space-y-2">
            {(activity?.agents.agents ?? []).map((agent: Agent) => (
              <li key={agent.id} className="flex items-center justify-between text-sm">
                <span>
                  {agent.computer_name}
                  <span className="text-slate-500"> · {agent.windows_username}</span>
                </span>
                <StatusPill value={agent.connection_status} />
              </li>
            ))}
            {activity && activity.agents.agents.length === 0 && <li className="text-sm text-slate-500">No agents registered.</li>}
          </ul>
        </section>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-[2fr_1fr]">
        <section className="card overflow-hidden">
          <h2 className="px-4 pt-4 font-semibold">Recent file activity</h2>
          <div className="overflow-x-auto">
            <table className="mt-2 w-full text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  {["File", "Printer", "Employee", "Computer", "Activity", "Date", "Time", "Status"].map((heading) => (
                    <th key={heading} className="px-4 py-2 font-semibold">
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(recent?.items ?? []).map((event) => (
                  <tr key={event.id} className="border-t border-line">
                    <td className="px-4 py-2 font-medium">
                      {event.file_id ? (
                        <Link className="text-pine hover:underline" to={`/history/${event.file_id}`}>
                          {event.file_name || "(monitoring)"}
                        </Link>
                      ) : (
                        event.file_name || "(monitoring)"
                      )}
                    </td>
                    <td className="px-4 py-2">{event.printer_name || "—"}</td>
                    <td className="px-4 py-2">{event.employee_username || "—"}</td>
                    <td className="px-4 py-2">{event.computer_name || "—"}</td>
                    <td className="px-4 py-2">
                      <ActivityPill value={event.event_type} />
                    </td>
                    <td className="px-4 py-2">{formatDate(event.detected_at)}</td>
                    <td className="px-4 py-2">{formatTime(event.detected_at)}</td>
                    <td className="px-4 py-2">
                      <StatusPill value={event.status_after} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {recent && recent.items.length === 0 && <p className="px-4 py-6 text-sm text-slate-500">No activity on this day.</p>}
          </div>
        </section>
        <section className="card p-4">
          <h2 className="mb-3 font-semibold">Printer activity</h2>
          <ul className="space-y-3">
            {(activity?.printers ?? []).map((printer) => (
              <li key={printer.printer_name} className="text-sm">
                <div className="flex justify-between font-medium">
                  <span>{printer.printer_name}</span>
                  <span>{printer.total}</span>
                </div>
                <div className="text-slate-500">
                  {printer.added} added · {printer.modified} modified · {printer.deleted} deleted
                </div>
              </li>
            ))}
            {activity && activity.printers.length === 0 && <li className="text-sm text-slate-500">No printer activity in this range.</li>}
          </ul>
          <div className="mt-4 text-xs text-slate-500">
            Recent rows also carry a record class. <RecordPill value="observed" /> means the agent saw the change while it was running.
          </div>
        </section>
      </div>
    </div>
  );
}
