import { FormEvent, useEffect, useState } from "react";
import { PageHeader } from "../components/StatusBadge";
import { api, downloadReport, timezoneOffsetMinutes } from "../services/api";
import type { Facets } from "../types";

const REPORTS = [
  ["activity", "Complete activity history"],
  ["daily_additions", "Daily file additions"],
  ["printer", "Printer-wise report"],
  ["employee", "Employee-wise report"],
  ["deleted", "Deleted files"],
  ["modified", "Modified and replaced files"],
  ["file_history", "Individual file history"],
];

export function ReportsPage() {
  const [facets, setFacets] = useState<Facets | null>(null);
  const [reportType, setReportType] = useState("activity");
  const [format, setFormat] = useState("xlsx");
  const [search, setSearch] = useState("");
  const [printer, setPrinter] = useState("");
  const [employee, setEmployee] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api<Facets>("/api/events/facets").then(setFacets).catch(() => undefined);
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    const params = new URLSearchParams({
      report_type: reportType,
      format,
      tz_offset_minutes: String(timezoneOffsetMinutes()),
    });
    if (search) params.set("search", search);
    if (printer) params.set("printer", printer);
    if (employee) params.set("employee", employee);
    if (from) params.set("date_from", new Date(`${from}T00:00:00`).toISOString());
    if (to) params.set("date_to", new Date(`${to}T23:59:59`).toISOString());
    try {
      await downloadReport(params, `${reportType}.${format}`);
      setMessage("Export downloaded. Excel workbooks include activity, summary, and printer sheets. Times use this computer’s timezone.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    }
  }

  return (
    <div>
      <PageHeader
        title="Reports and exports"
        subtitle="Exports use the agent’s detection time, the copy-completion time, and the UTC time the server received the event."
      />
      <form onSubmit={submit} className="card grid max-w-3xl gap-3 p-4 md:grid-cols-2">
        <label>
          <span className="label">Report</span>
          <select className="field" value={reportType} onChange={(e) => setReportType(e.target.value)}>
            {REPORTS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span className="label">Format</span>
          <select className="field" value={format} onChange={(e) => setFormat(e.target.value)}>
            <option value="xlsx">Excel (.xlsx)</option>
            <option value="csv">CSV</option>
          </select>
        </label>
        <label className="md:col-span-2">
          <span className="label">Filename, ISBN, or hash</span>
          <input className="field" value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        <label>
          <span className="label">Printer</span>
          <select className="field" value={printer} onChange={(e) => setPrinter(e.target.value)}>
            <option value="">All</option>
            {(facets?.printers ?? []).map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        <label>
          <span className="label">Employee</span>
          <select className="field" value={employee} onChange={(e) => setEmployee(e.target.value)}>
            <option value="">All</option>
            {(facets?.employees ?? []).map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        <label>
          <span className="label">From</span>
          <input className="field" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label>
          <span className="label">To</span>
          <input className="field" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
        <div className="md:col-span-2">
          <button className="btn-primary">Download</button>
        </div>
      </form>
      {message && <p className="mt-3 text-sm text-slate-600">{message}</p>}
      {error && <p className="mt-3 text-sm text-rose-700">{error}</p>}
    </div>
  );
}
