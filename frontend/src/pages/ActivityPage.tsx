import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ActivityPill, PageHeader, RecordPill, StatusPill } from "../components/StatusBadge";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { api, formatDate, formatSize, formatTime } from "../services/api";
import type { EventPage, Facets } from "../types";

const SORTS = [
  ["detected_at_desc", "Latest first"],
  ["detected_at_asc", "Oldest first"],
  ["name_asc", "Filename A–Z"],
  ["name_desc", "Filename Z–A"],
  ["size_desc", "Largest first"],
];

export function ActivityPage() {
  const [params, setParams] = useSearchParams();
  const [pageData, setPageData] = useState<EventPage | null>(null);
  const [facets, setFacets] = useState<Facets | null>(null);
  const [error, setError] = useState("");

  const search = params.get("search") ?? "";
  const page = Number(params.get("page") ?? "1");

  const load = useCallback(() => {
    const query = new URLSearchParams(params);
    if (!query.get("page")) query.set("page", "1");
    if (!query.get("page_size")) query.set("page_size", "25");
    if (!query.get("sort")) query.set("sort", "detected_at_desc");
    api<Facets>("/api/events/facets").then(setFacets).catch(() => undefined);
    api<EventPage>(`/api/events?${query.toString()}`)
      .then((body) => {
        setPageData(body);
        setError("");
      })
      .catch((err: Error) => setError(err.message));
  }, [params]);

  useEffect(() => {
    load();
  }, [load]);

  useLiveRefresh(load);

  function update(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "page") next.set("page", "1");
    setParams(next);
  }

  const totalPages = pageData ? Math.max(1, Math.ceil(pageData.total / pageData.page_size)) : 1;

  return (
    <div>
      <PageHeader
        title="File activity"
        subtitle="Search by filename, ISBN, or SHA-256. New copies appear here on their own while this page is open."
      />
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      <div className="card mb-4 grid gap-3 p-4 md:grid-cols-4">
        <label className="md:col-span-2">
          <span className="label">Search</span>
          <input className="field" value={search} placeholder="9789354401234 or a hash" onChange={(e) => update("search", e.target.value)} />
        </label>
        <Select label="Printer" value={params.get("printer") ?? ""} options={facets?.printers ?? []} onChange={(value) => update("printer", value)} />
        <Select label="Employee" value={params.get("employee") ?? ""} options={facets?.employees ?? []} onChange={(value) => update("employee", value)} />
        <Select label="Computer" value={params.get("computer") ?? ""} options={facets?.computers ?? []} onChange={(value) => update("computer", value)} />
        <Select label="Activity" value={params.get("activity") ?? ""} options={facets?.activities ?? []} onChange={(value) => update("activity", value)} />
        <Select label="File type" value={params.get("file_type") ?? ""} options={facets?.file_types ?? []} onChange={(value) => update("file_type", value)} />
        <Select label="Status" value={params.get("status") ?? ""} options={facets?.statuses ?? []} onChange={(value) => update("status", value)} />
        <label>
          <span className="label">From</span>
          <input className="field" type="date" value={params.get("date_from")?.slice(0, 10) ?? ""} onChange={(e) => update("date_from", e.target.value ? new Date(`${e.target.value}T00:00:00`).toISOString() : "")} />
        </label>
        <label>
          <span className="label">To</span>
          <input className="field" type="date" value={params.get("date_to")?.slice(0, 10) ?? ""} onChange={(e) => update("date_to", e.target.value ? new Date(`${e.target.value}T23:59:59`).toISOString() : "")} />
        </label>
        <label>
          <span className="label">Sort</span>
          <select className="field" value={params.get("sort") ?? "detected_at_desc"} onChange={(e) => update("sort", e.target.value)}>
            {SORTS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="card overflow-x-auto">
        <table className="w-full min-w-[1100px] text-left text-sm">
          <thead className="text-xs uppercase tracking-wide text-slate-500">
            <tr>
              {["File", "Printer", "Employee", "Computer", "Folder", "Size", "Date", "Time", "Activity", "Status", "Record"].map((heading) => (
                <th key={heading} className="px-3 py-3 font-semibold">
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(pageData?.items ?? []).map((event) => (
              <tr key={event.id} className="border-t border-line">
                <td className="px-3 py-2 font-medium">
                  {event.file_id ? (
                    <Link className="text-pine hover:underline" to={`/history/${event.file_id}`}>
                      {event.file_name || "(monitoring)"}
                    </Link>
                  ) : (
                    event.file_name || "(monitoring)"
                  )}
                </td>
                <td className="px-3 py-2">{event.printer_name || "—"}</td>
                <td className="px-3 py-2">{event.employee_username || "—"}</td>
                <td className="px-3 py-2">{event.computer_name || "—"}</td>
                <td className="max-w-[220px] truncate px-3 py-2" title={event.folder_path}>
                  {event.folder_path || "—"}
                </td>
                <td className="px-3 py-2">{formatSize(event.file_size)}</td>
                <td className="px-3 py-2">{formatDate(event.detected_at)}</td>
                <td className="px-3 py-2">{formatTime(event.detected_at)}</td>
                <td className="px-3 py-2">
                  <ActivityPill value={event.event_type} />
                </td>
                <td className="px-3 py-2">
                  <StatusPill value={event.status_after} />
                </td>
                <td className="px-3 py-2">
                  <RecordPill value={event.record_class} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {pageData && pageData.items.length === 0 && <p className="px-4 py-8 text-sm text-slate-500">No events match these filters.</p>}
      </div>
      <div className="mt-3 flex items-center justify-between text-sm">
        <span className="text-slate-500">{pageData ? `${pageData.total} events` : ""}</span>
        <div className="flex gap-2">
          <button className="btn-ghost" disabled={page <= 1} onClick={() => update("page", String(page - 1))}>
            Previous
          </button>
          <span className="px-2 py-2">
            {page} / {totalPages}
          </span>
          <button className="btn-ghost" disabled={page >= totalPages} onClick={() => update("page", String(page + 1))}>
            Next
          </button>
        </div>
      </div>
    </div>
  );
}

function Select({ label, value, options, onChange }: { label: string; value: string; options: string[]; onChange: (value: string) => void }) {
  return (
    <label>
      <span className="label">{label}</span>
      <select className="field" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">All</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    </label>
  );
}
