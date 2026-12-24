import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ActivityPill, PageHeader } from "../components/StatusBadge";
import { useAuth } from "../hooks/useAuth";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { api, formatDate, formatTime } from "../services/api";
import type { AttributedNasEventPage, AuditServerStatus, EmployeeRecord, NasLocation } from "../types";

export function EmployeeActivityPage() {
  const { user } = useAuth();
  const [rows, setRows] = useState<AttributedNasEventPage | null>(null);
  const [employees, setEmployees] = useState<EmployeeRecord[]>([]);
  const [servers, setServers] = useState<AuditServerStatus[]>([]);
  const [locations, setLocations] = useState<NasLocation[]>([]);
  const [employee, setEmployee] = useState("");
  const [computer, setComputer] = useState("");
  const [nasId, setNasId] = useState("");
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    employee_name: "",
    windows_username: "",
    domain: "",
    sid: "",
    department: "",
  });

  async function load() {
    const params = new URLSearchParams({ page: "1", page_size: "50" });
    if (employee) params.set("employee", employee);
    if (computer) params.set("computer", computer);
    if (nasId) params.set("nas_id", nasId);
    const [activity, people, serverRows, locationRows] = await Promise.all([
      api<AttributedNasEventPage>(`/api/attribution/employees/activity?${params.toString()}`),
      api<EmployeeRecord[]>("/api/attribution/employees"),
      api<AuditServerStatus[]>("/api/attribution/servers"),
      api<NasLocation[]>("/api/nas"),
    ]);
    setRows(activity);
    setEmployees(people);
    setServers(serverRows);
    setLocations(locationRows);
    setError("");
  }

  useEffect(() => {
    load().catch((err: Error) => setError(err.message));
  }, [employee, computer, nasId]);

  useLiveRefresh(() => {
    load().catch((err: Error) => setError(err.message));
  }, 5000);

  async function saveEmployee(event: FormEvent) {
    event.preventDefault();
    try {
      await api("/api/attribution/employees", { method: "POST", body: JSON.stringify(form) });
      setForm({ employee_name: "", windows_username: "", domain: "", sid: "", department: "" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the employee");
    }
  }

  return (
    <div>
      <PageHeader
        title="Employee Activity"
        subtitle="Only operations with one matching Windows Security audit record are listed. The monitoring computer is not used as the employee."
      />
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      <div className="mb-4 grid gap-3 md:grid-cols-2">
        {servers.map((server) => (
          <div key={server.id} className="card px-4 py-3 text-sm">
            <div className="font-semibold">{server.name}</div>
            <div className="text-slate-500">{server.enabled ? "Collection enabled" : "Collection not enabled"}</div>
            <div className="text-slate-500">{server.last_success_at ? `Last collection ${formatDate(server.last_success_at)} ${formatTime(server.last_success_at)}` : "No successful collection yet"}</div>
            {server.last_error && <div className="mt-1 text-rose-700">{server.last_error}</div>}
            {server.gap_detected && <div className="mt-1 text-amber-800">A Security log gap or clear was detected.</div>}
          </div>
        ))}
      </div>
      <form className="card mb-4 grid gap-3 p-4 md:grid-cols-4" onSubmit={(event) => event.preventDefault()}>
        <input className="field" placeholder="Employee" value={employee} onChange={(event) => setEmployee(event.target.value)} />
        <input className="field" placeholder="Source computer or IP" value={computer} onChange={(event) => setComputer(event.target.value)} />
        <select className="field" value={nasId} onChange={(event) => setNasId(event.target.value)}>
          <option value="">All NAS locations</option>
          {locations.map((location) => <option key={location.id} value={location.id}>{location.name}</option>)}
        </select>
      </form>
      {user?.role === "admin" && (
        <form className="card mb-4 grid gap-3 p-4 md:grid-cols-3" onSubmit={saveEmployee}>
          <input className="field" placeholder="Employee name" value={form.employee_name} onChange={(event) => setForm({ ...form, employee_name: event.target.value })} required />
          <input className="field" placeholder="Windows username" value={form.windows_username} onChange={(event) => setForm({ ...form, windows_username: event.target.value })} />
          <input className="field" placeholder="Domain" value={form.domain} onChange={(event) => setForm({ ...form, domain: event.target.value })} />
          <input className="field" placeholder="SID" value={form.sid} onChange={(event) => setForm({ ...form, sid: event.target.value })} required />
          <input className="field" placeholder="Department" value={form.department} onChange={(event) => setForm({ ...form, department: event.target.value })} />
          <button className="btn-primary" type="submit">Save employee mapping</button>
        </form>
      )}
      <div className="card mb-4 overflow-x-auto">
        <table className="min-w-full text-left text-sm">
          <thead className="border-b border-line text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">Employee</th>
              <th className="px-4 py-3">Windows user</th>
              <th className="px-4 py-3">SID</th>
              <th className="px-4 py-3">Department</th>
              <th className="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody>
            {employees.map((person) => (
              <tr key={person.id} className="border-b border-line last:border-0">
                <td className="px-4 py-3">{person.employee_name}</td>
                <td className="px-4 py-3">{person.domain ? `${person.domain}\\${person.windows_username}` : person.windows_username}</td>
                <td className="px-4 py-3 font-mono text-xs">{person.sid}</td>
                <td className="px-4 py-3">{person.department || "—"}</td>
                <td className="px-4 py-3">{person.active ? "Active" : "Inactive"}</td>
              </tr>
            ))}
            {employees.length === 0 && <tr><td className="px-4 py-6 text-slate-500" colSpan={5}>No employee mappings yet.</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="card overflow-x-auto">
        <table className="min-w-full text-left text-sm">
          <thead className="border-b border-line text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">Employee</th>
              <th className="px-4 py-3">Windows user</th>
              <th className="px-4 py-3">Source IP</th>
              <th className="px-4 py-3">NAS</th>
              <th className="px-4 py-3">File</th>
              <th className="px-4 py-3">Activity</th>
              <th className="px-4 py-3">Date</th>
              <th className="px-4 py-3">Time</th>
            </tr>
          </thead>
          <tbody>
            {rows?.items.map((row) => (
              <tr key={row.id} className="border-b border-line last:border-0">
                <td className="px-4 py-3">{row.employee_name || "—"}</td>
                <td className="px-4 py-3">{row.windows_username}</td>
                <td className="px-4 py-3">{row.source_ip || "—"}</td>
                <td className="px-4 py-3">{row.nas_name}</td>
                <td className="px-4 py-3">
                  {row.node_id ? <Link className="text-pine" to={`/nas/files/${row.node_id}`}>{row.file_name}</Link> : row.file_name}
                </td>
                <td className="px-4 py-3"><ActivityPill value={row.event_type} /></td>
                <td className="px-4 py-3">{formatDate(row.detected_at)}</td>
                <td className="px-4 py-3">{formatTime(row.detected_at)}</td>
              </tr>
            ))}
            {rows && rows.items.length === 0 && <tr><td className="px-4 py-6 text-slate-500" colSpan={8}>No verified employee activity yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
