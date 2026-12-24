import { FormEvent, useEffect, useState } from "react";
import { NasTabs } from "../components/NasTabs";
import { PageHeader, StatusPill } from "../components/StatusBadge";
import { useAuth } from "../hooks/useAuth";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { api, formatStamp } from "../services/api";
import type { NasAccessIssue, NasLocation } from "../types";

const emptyForm = { name: "", unc_path: "", scan_interval_seconds: "300", stable_seconds: "2" };

export function NasLocationsPage() {
  const { user } = useAuth();
  const admin = user?.role === "admin";
  const [rows, setRows] = useState<NasLocation[]>([]);
  const [issues, setIssues] = useState<NasAccessIssue[]>([]);
  const [access, setAccess] = useState<{ username: string; configured: boolean } | null>(null);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function load() {
    try {
      const [body, login, issueRows] = await Promise.all([
        api<NasLocation[]>("/api/nas"),
        api<{ username: string; configured: boolean }>("/api/nas/access"),
        api<NasAccessIssue[]>("/api/nas/issues"),
      ]);
      setRows(body);
      setAccess(login);
      setIssues(issueRows);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not refresh the NAS list");
    }
  }

  useEffect(() => {
    load();
  }, []);

  useLiveRefresh(() => {
    load();
  }, 5000);

  async function save(event: FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    const payload = {
      name: form.name,
      unc_path: form.unc_path,
      scan_interval_seconds: Number(form.scan_interval_seconds),
      stable_seconds: Number(form.stable_seconds),
      enabled: true,
    };
    try {
      if (editing) {
        await api(`/api/nas/${editing}`, { method: "PUT", body: JSON.stringify(payload) });
      } else {
        await api("/api/nas", { method: "POST", body: JSON.stringify(payload) });
      }
      setForm(emptyForm);
      setEditing(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the location");
    }
  }

  async function requestScan(row: NasLocation) {
    setError("");
    setMessage(
      row.status === "scanning"
        ? "Already scanning. The totals stay at the saved count. The checked number shows how many folders this pass has finished."
        : "Scan requested.",
    );
    try {
      const result = await api<{ status: string; message?: string }>(`/api/nas/${row.id}/scan`, { method: "POST" });
      if (result.message) setMessage(result.message);
      await load();
    } catch (err) {
      setMessage("");
      setError(err instanceof Error ? err.message : "Could not start the scan");
    }
  }

  async function testPath(path: string) {
    setError("");
    try {
      const result = await api<{ reachable: boolean; message: string }>("/api/nas/probe", {
        method: "POST",
        body: JSON.stringify({ unc_path: path }),
      });
      setMessage(result.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Connection test failed");
    }
  }

  function beginEdit(row: NasLocation) {
    setEditing(row.id);
    setForm({
      name: row.name,
      unc_path: row.unc_path,
      scan_interval_seconds: String(row.scan_interval_seconds),
      stable_seconds: String(row.stable_seconds),
    });
  }

  return (
    <div>
      <PageHeader
        title="NAS Monitoring"
        subtitle="Paste the path from the File Explorer address bar. It can include folders under the share, for example \\publishing\gph\GyanKalpazGennextOwn\Gyan Publishing House_97881212. The computer name alone is not enough."
      />
      <NasTabs />
      {access?.configured ? (
        <p className="mb-3 text-sm text-slate-600">
          The server signs in to password-protected shares as <span className="font-semibold">{access.username}</span>. The password stays in the server environment.
        </p>
      ) : (
        <p className="mb-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">
          No NAS login is configured. Set NAS_USERNAME and NAS_PASSWORD for the server, then restart it.
        </p>
      )}
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      {message && <p className="mb-3 text-sm text-pine">{message}</p>}
      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <CountCard
          label="Total folders"
          value={rows.reduce((sum, row) => sum + row.folder_count, 0)}
          scanning={rows.some((row) => row.status === "scanning")}
          progress={rows.reduce((sum, row) => sum + (row.checked_folders || 0), 0)}
        />
        <CountCard
          label="Total files"
          value={rows.reduce((sum, row) => sum + row.file_count, 0)}
          scanning={rows.some((row) => row.status === "scanning")}
        />
      </div>
      {admin && (
        <form className="card mb-5 grid gap-3 p-4 md:grid-cols-2" onSubmit={save}>
          <label className="block">
            <span className="label">NAS name</span>
            <input className="field" value={form.name} required onChange={(event) => setForm({ ...form, name: event.target.value })} />
          </label>
          <label className="block">
            <span className="label">Full network path</span>
            <input className="field" placeholder="\\publishing\gph\GyanKalpazGennextOwn\Gyan Publishing House_97881212" value={form.unc_path} required onChange={(event) => setForm({ ...form, unc_path: event.target.value })} />
          </label>
          <label className="block">
            <span className="label">Scan interval (seconds)</span>
            <input className="field" type="number" min={15} value={form.scan_interval_seconds} onChange={(event) => setForm({ ...form, scan_interval_seconds: event.target.value })} />
          </label>
          <label className="block">
            <span className="label">Stable copy wait (seconds)</span>
            <input className="field" type="number" min={0} step="0.5" value={form.stable_seconds} onChange={(event) => setForm({ ...form, stable_seconds: event.target.value })} />
          </label>
          <div className="flex flex-wrap gap-2 md:col-span-2">
            <button className="btn-primary" type="submit">{editing ? "Save location" : "Add location"}</button>
            <button className="btn-ghost" type="button" onClick={() => testPath(form.unc_path)}>Test connection</button>
            {editing && (
              <button className="btn-ghost" type="button" onClick={() => { setEditing(null); setForm(emptyForm); }}>
                Cancel
              </button>
            )}
          </div>
        </form>
      )}
      {issues.length > 0 && (
        <div className="card mb-4 p-4">
          <h2 className="mb-2 font-semibold">Inaccessible folders</h2>
          <p className="mb-3 text-sm text-slate-600">Permission errors are listed separately. A folder that cannot be read does not stop the other NAS locations.</p>
          <ul className="space-y-2 text-sm">
            {issues.slice(0, 20).map((issue) => (
              <li key={issue.id}>
                <span className="font-semibold">{issue.nas_name}</span>
                <span className="text-slate-500"> · {issue.kind === "permission" ? "Permission denied" : "Unreachable"}</span>
                <div className="font-mono text-xs">{issue.full_path}</div>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="card overflow-x-auto">
        <table className="min-w-full text-left text-sm">
          <thead className="border-b border-line text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">NAS name</th>
              <th className="px-4 py-3">Network path</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Folders</th>
              <th className="px-4 py-3">Files</th>
              <th className="px-4 py-3">Last scan</th>
              {admin && <th className="px-4 py-3">Actions</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className="border-b border-line last:border-0">
                <td className="px-4 py-3 font-semibold">{row.name}</td>
                <td className="px-4 py-3 font-mono text-xs">{row.unc_path}</td>
                <td className="px-4 py-3">
                  <StatusPill value={row.status} />
                  {row.baseline_completed && row.status === "connected" && (
                    <div className="mt-1 text-xs text-slate-500">{row.notifications_active ? "Live monitoring" : "Scan monitoring"}</div>
                  )}
                  {row.last_error && row.status !== "connected" && <div className="mt-1 max-w-xs text-xs text-slate-500">{row.last_error}</div>}
                </td>
                <td className="px-4 py-3 text-base font-semibold">
                  {row.folder_count.toLocaleString()}
                  {row.status === "scanning" && (
                    <div className="text-xs font-normal text-slate-500">{(row.checked_folders || 0).toLocaleString()} checked</div>
                  )}
                </td>
                <td className="px-4 py-3 text-base font-semibold">
                  {row.file_count.toLocaleString()}
                  {row.status === "scanning" && <div className="text-xs font-normal text-slate-500">saved</div>}
                </td>
                <td className="px-4 py-3">{row.last_success_at ? formatStamp(row.last_success_at) : "—"}</td>
                {admin && (
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-2">
                      <button className="btn-ghost" type="button" onClick={() => beginEdit(row)}>Edit</button>
                      <button className="btn-ghost" type="button" onClick={() => api(`/api/nas/${row.id}`, { method: "PUT", body: JSON.stringify({ enabled: !row.enabled }) }).then(load)}>
                        {row.enabled ? "Disable" : "Enable"}
                      </button>
                      <button className="btn-ghost" type="button" onClick={() => requestScan(row)}>Scan</button>
                      <button className="btn-ghost" type="button" onClick={() => testPath(row.unc_path)}>Test</button>
                      <button className="btn-ghost" type="button" onClick={() => api(`/api/nas/${row.id}`, { method: "DELETE" }).then(load)}>Remove</button>
                    </div>
                  </td>
                )}
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td className="px-4 py-6 text-slate-500" colSpan={admin ? 7 : 6}>No network locations configured.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function CountCard({ label, value, scanning, progress }: { label: string; value: number; scanning: boolean; progress?: number }) {
  return (
    <div className="card px-4 py-3">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-3xl font-semibold">{value.toLocaleString()}</div>
      {scanning && progress != null && progress > 0 && (
        <div className="text-xs text-slate-500">{progress.toLocaleString()} checked this pass</div>
      )}
      {scanning && progress == null && (
        <div className="text-xs text-slate-500">This total changes when new files are found</div>
      )}
    </div>
  );
}
