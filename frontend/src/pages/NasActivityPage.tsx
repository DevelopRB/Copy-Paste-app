import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { NasTabs } from "../components/NasTabs";
import { ActivityPill, PageHeader } from "../components/StatusBadge";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { activityLabel, api, downloadAuthorized, formatDate, formatSize, formatTime, timezoneOffsetMinutes } from "../services/api";
import type { NasEventPage, NasLocation, NasSummary } from "../types";

const ACTIVITIES = [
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
];

export function NasActivityPage() {
  const [locations, setLocations] = useState<NasLocation[]>([]);
  const [summary, setSummary] = useState<NasSummary | null>(null);
  const [pageData, setPageData] = useState<NasEventPage | null>(null);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState("detected_at_desc");
  const [filters, setFilters] = useState({
    search: "",
    nas_id: "",
    activity: "",
    extension: "",
    folder: "",
    employee: "",
    computer: "",
    date_from: "",
    date_to: "",
  });
  const [draft, setDraft] = useState(filters);

  function query(nextPage = page) {
    const params = new URLSearchParams();
    params.set("page", String(nextPage));
    params.set("page_size", "25");
    params.set("sort", sort);
    if (filters.search) params.set("search", filters.search);
    if (filters.nas_id) params.set("nas_id", filters.nas_id);
    if (filters.activity) params.set("activity", filters.activity);
    if (filters.extension) params.set("extension", filters.extension);
    if (filters.folder) params.set("folder", filters.folder);
    if (filters.employee) params.set("employee", filters.employee);
    if (filters.computer) params.set("computer", filters.computer);
    if (filters.date_from) params.set("date_from", new Date(`${filters.date_from}T00:00:00`).toISOString());
    if (filters.date_to) params.set("date_to", new Date(`${filters.date_to}T23:59:59`).toISOString());
    return params;
  }

  function todayQuery() {
    const now = new Date();
    const month = `${now.getMonth() + 1}`.padStart(2, "0");
    const date = `${now.getDate()}`.padStart(2, "0");
    const day = `${now.getFullYear()}-${month}-${date}`;
    const from = new Date(`${day}T00:00:00`).toISOString();
    const to = new Date(`${day}T23:59:59`).toISOString();
    return `date_from=${encodeURIComponent(from)}&date_to=${encodeURIComponent(to)}`;
  }

  async function load(nextPage = page) {
    const [locationRows, events, summaryBody] = await Promise.all([
      api<NasLocation[]>("/api/nas"),
      api<NasEventPage>(`/api/nas/events?${query(nextPage).toString()}`),
      api<NasSummary>(`/api/nas/summary?${todayQuery()}`),
    ]);
    setLocations(locationRows);
    setPageData(events);
    setSummary(summaryBody);
    setError("");
  }

  useEffect(() => {
    load().catch((err: Error) => setError(err.message));
  }, [page, sort, filters]);

  useLiveRefresh(() => {
    load().catch((err: Error) => setError(err.message));
  }, 5000);

  function applyFilters(event: FormEvent) {
    event.preventDefault();
    setPage(1);
    setFilters(draft);
  }

  async function exportReport(format: "xlsx" | "csv") {
    const params = query(1);
    params.set("format", format);
    params.set("tz_offset_minutes", String(timezoneOffsetMinutes()));
    const report = filters.activity === "FILE_ADDED" ? "added" : filters.activity === "FILE_DELETED" ? "deleted" : filters.activity === "FILE_MODIFIED" ? "modified" : filters.folder ? "folder" : filters.nas_id ? "nas" : "activity";
    params.set("report_type", report);
    await downloadAuthorized(`/api/nas/reports/export?${params.toString()}`, format === "csv" ? "nas-activity.csv" : "nas-activity.xlsx");
  }

  const totalPages = pageData ? Math.max(1, Math.ceil(pageData.total / pageData.page_size)) : 1;

  return (
    <div>
      <PageHeader
        title="NAS Activity"
        subtitle="Reconstructed rows were found by a later scan. Their time is when the server noticed the change, not a verified copy time. Employee and computer are the monitoring service, because a share listing does not name the person who copied the file."
        action={
          <div className="flex gap-2">
            <button className="btn-primary" type="button" onClick={() => exportReport("xlsx").catch((err: Error) => setError(err.message))}>Export Excel</button>
            <button className="btn-ghost" type="button" onClick={() => exportReport("csv").catch((err: Error) => setError(err.message))}>Export CSV</button>
          </div>
        }
      />
      <NasTabs />
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <SummaryCard label="NAS locations" value={summary ? String(summary.locations) : "—"} detail={summary ? `${summary.connected} connected, ${summary.disconnected} disconnected` : ""} />
        <SummaryCard label="Folders" value={summary ? summary.folders.toLocaleString() : "—"} detail={summary ? `${summary.files.toLocaleString()} files` : ""} />
        <SummaryCard label="Added today" value={summary ? summary.files_added_today.toLocaleString() : "—"} detail={summary ? `${summary.files_deleted_today.toLocaleString()} deleted today` : ""} />
        <SummaryCard label="Permission errors" value={summary ? summary.permission_errors.toLocaleString() : "—"} detail={summary ? `${summary.inaccessible_folders.toLocaleString()} inaccessible folders` : ""} />
      </div>
      <form className="card mb-4 grid gap-3 p-4 md:grid-cols-4" onSubmit={applyFilters}>
        <input className="field" placeholder="Filename, ISBN, or path" value={draft.search} onChange={(event) => setDraft({ ...draft, search: event.target.value })} />
        <select className="field" value={draft.nas_id} onChange={(event) => setDraft({ ...draft, nas_id: event.target.value })}>
          <option value="">All NAS locations</option>
          {locations.map((location) => <option key={location.id} value={location.id}>{location.name}</option>)}
        </select>
        <select className="field" value={draft.activity} onChange={(event) => setDraft({ ...draft, activity: event.target.value })}>
          <option value="">All activity</option>
          {ACTIVITIES.map((item) => <option key={item} value={item}>{activityLabel(item)}</option>)}
        </select>
        <input className="field" placeholder="Extension, such as pdf" value={draft.extension} onChange={(event) => setDraft({ ...draft, extension: event.target.value })} />
        <input className="field" placeholder="Folder path" value={draft.folder} onChange={(event) => setDraft({ ...draft, folder: event.target.value })} />
        <input className="field" placeholder="Employee" value={draft.employee} onChange={(event) => setDraft({ ...draft, employee: event.target.value })} />
        <input className="field" placeholder="Computer" value={draft.computer} onChange={(event) => setDraft({ ...draft, computer: event.target.value })} />
        <select className="field" value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="detected_at_desc">Latest first</option>
          <option value="detected_at_asc">Oldest first</option>
          <option value="name_asc">Filename A–Z</option>
          <option value="size_desc">Largest first</option>
        </select>
        <input className="field" type="date" value={draft.date_from} onChange={(event) => setDraft({ ...draft, date_from: event.target.value })} />
        <input className="field" type="date" value={draft.date_to} onChange={(event) => setDraft({ ...draft, date_to: event.target.value })} />
        <button className="btn-primary" type="submit">Apply filters</button>
      </form>
      <div className="card overflow-x-auto">
        <table className="min-w-full text-left text-sm">
          <thead className="border-b border-line text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">NAS</th>
              <th className="px-4 py-3">File name</th>
              <th className="px-4 py-3">Complete path</th>
              <th className="px-4 py-3">Activity</th>
              <th className="px-4 py-3">File size</th>
              <th className="px-4 py-3">Date</th>
              <th className="px-4 py-3">Time</th>
            </tr>
          </thead>
          <tbody>
            {pageData?.items.map((row) => (
              <tr key={row.id} className="border-b border-line last:border-0">
                <td className="px-4 py-3 font-semibold">{row.nas_name}</td>
                <td className="px-4 py-3">
                  {row.node_id ? <Link className="font-semibold text-pine" to={`/nas/files/${row.node_id}`}>{row.file_name}</Link> : row.file_name}
                </td>
                <td className="px-4 py-3 font-mono text-xs">{row.relative_path || row.full_path}</td>
                <td className="px-4 py-3">
                  <ActivityPill value={row.event_type} />
                  {row.verification_status !== "observed" && <div className="mt-1 text-xs text-amber-800">Reconstructed</div>}
                </td>
                <td className="px-4 py-3">{formatSize(row.file_size)}</td>
                <td className="px-4 py-3">{formatDate(row.detected_at)}</td>
                <td className="px-4 py-3">{formatTime(row.detected_at)}</td>
              </tr>
            ))}
            {pageData && pageData.items.length === 0 && (
              <tr><td className="px-4 py-6 text-slate-500" colSpan={7}>No NAS activity matches these filters.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex items-center justify-between text-sm">
        <span className="text-slate-500">{pageData ? `${pageData.total} events` : ""}</span>
        <div className="flex gap-2">
          <button className="btn-ghost" type="button" disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>Previous</button>
          <span className="px-2 py-2">{page} / {totalPages}</span>
          <button className="btn-ghost" type="button" disabled={page >= totalPages} onClick={() => setPage((current) => current + 1)}>Next</button>
        </div>
      </div>
    </div>
  );
}

function SummaryCard({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <div className="card px-4 py-3">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {detail && <div className="text-xs text-slate-500">{detail}</div>}
    </div>
  );
}
