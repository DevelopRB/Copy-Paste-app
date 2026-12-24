import { FormEvent, useEffect, useState } from "react";
import { PasswordField } from "../components/PasswordField";
import { Notice, PageHeader } from "../components/StatusBadge";
import { useAuth } from "../hooks/useAuth";
import { api, formatStamp } from "../services/api";
import type { AuditRow, User } from "../types";
import type { UpdateInfo } from "../components/UpdateBanner";

export function SettingsPage() {
  const { user, refresh } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [users, setUsers] = useState<User[]>([]);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"admin" | "operator">("operator");
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [updateMessage, setUpdateMessage] = useState("");

  useEffect(() => {
    api<UpdateInfo>("/api/updates")
      .then(setUpdate)
      .catch(() => setUpdate(null));
  }, []);

  useEffect(() => {
    if (user?.role !== "admin") return;
    Promise.all([api<User[]>("/api/auth/users"), api<AuditRow[]>("/api/audit")])
      .then(([userRows, auditRows]) => {
        setUsers(userRows);
        setAudit(auditRows);
      })
      .catch((err: Error) => setError(err.message));
  }, [user?.role]);

  async function changePassword(event: FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      await api("/api/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      setCurrentPassword("");
      setNewPassword("");
      setMessage("Password updated.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not change password");
    }
  }

  async function createUser(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api("/api/auth/users", {
        method: "POST",
        body: JSON.stringify({ username, full_name: fullName, password, role }),
      });
      setUsername("");
      setFullName("");
      setPassword("");
      const [userRows, auditRows] = await Promise.all([api<User[]>("/api/auth/users"), api<AuditRow[]>("/api/audit")]);
      setUsers(userRows);
      setAudit(auditRows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create user");
    }
  }

  return (
    <div>
      <PageHeader
        title="Settings"
        subtitle="Accounts, password changes, and the administrative audit log. File history itself cannot be edited or deleted."
      />
      {user?.must_change_password && (
        <Notice>This account is still using a first-run password. Change it before relying on the audit trail.</Notice>
      )}
      <section className="card mb-4 max-w-xl space-y-3 p-4">
        <h2 className="font-semibold">Application updates</h2>
        <p className="text-sm text-slate-700">
          Installed version {update?.current_version || "…"}.
          {update?.update_available
            ? ` Version ${update.latest_version} is ready on GitHub.`
            : " This is the latest release GitHub reported."}
        </p>
        {update?.error && <p className="text-sm text-rose-700">{update.error}</p>}
        {user?.role === "admin" && update?.update_available && (
          <button
            className="btn-primary"
            onClick={async () => {
              setUpdateMessage("");
              try {
                const result = await api<{ message: string; download_url?: string }>("/api/updates/install", { method: "POST" });
                setUpdateMessage(result.message);
                if (result.download_url) window.open(result.download_url, "_blank", "noopener,noreferrer");
              } catch (err) {
                setUpdateMessage(err instanceof Error ? err.message : "The update could not be started.");
              }
            }}
          >
            Install update
          </button>
        )}
        {updateMessage && <p className="text-sm text-slate-700">{updateMessage}</p>}
      </section>
      <section className="card mb-4 max-w-xl p-4">
        <h2 className="mb-3 font-semibold">How a dispute is answered</h2>
        <ul className="list-disc space-y-2 pl-5 text-sm text-slate-700">
          <li>Detection time is when the agent first saw the file in the folder.</li>
          <li>Copy completion time is when the size stopped changing and the file could be read. The SHA-256 is calculated then.</li>
          <li>Server received time is the office server’s clock, stored in UTC.</li>
          <li>Windows created and modified timestamps are not used as the arrival time.</li>
          <li>If the computer was off or the agent was stopped, the gap is marked and those rows are reconciled, not observed.</li>
        </ul>
      </section>
      <form onSubmit={changePassword} className="card mb-4 max-w-xl space-y-3 p-4">
        <h2 className="font-semibold">Change password</h2>
        <PasswordField id="current-password" value={currentPassword} onChange={setCurrentPassword} placeholder="Current password" autoComplete="current-password" required />
        <PasswordField id="new-password" value={newPassword} onChange={setNewPassword} placeholder="New password" autoComplete="new-password" required minLength={8} />
        <button className="btn-primary">Update password</button>
      </form>
      {message && <p className="mb-3 text-sm text-emerald-800">{message}</p>}
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      {user?.role === "admin" && (
        <>
          <form onSubmit={createUser} className="card mb-4 grid max-w-3xl gap-3 p-4 md:grid-cols-2">
            <h2 className="font-semibold md:col-span-2">Add user</h2>
            <input className="field" placeholder="Username" value={username} onChange={(e) => setUsername(e.target.value)} required />
            <input className="field" placeholder="Full name" value={fullName} onChange={(e) => setFullName(e.target.value)} />
            <PasswordField id="temporary-password" value={password} onChange={setPassword} placeholder="Temporary password" autoComplete="new-password" required minLength={8} />
            <select className="field" value={role} onChange={(e) => setRole(e.target.value as "admin" | "operator")}>
              <option value="operator">Operator</option>
              <option value="admin">Administrator</option>
            </select>
            <button className="btn-primary md:col-span-2">Create user</button>
          </form>
          <section className="card mb-4 overflow-x-auto">
            <h2 className="px-4 pt-4 font-semibold">Users</h2>
            <table className="mt-2 w-full text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  {["Username", "Name", "Role", "Active"].map((heading) => (
                    <th key={heading} className="px-4 py-2 font-semibold">
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {users.map((row) => (
                  <tr key={row.id} className="border-t border-line">
                    <td className="px-4 py-2">{row.username}</td>
                    <td className="px-4 py-2">{row.full_name}</td>
                    <td className="px-4 py-2">{row.role}</td>
                    <td className="px-4 py-2">{row.is_active ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <section className="card overflow-x-auto">
            <h2 className="px-4 pt-4 font-semibold">Administrative audit</h2>
            <table className="mt-2 w-full text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  {["When", "User", "Action", "Entity"].map((heading) => (
                    <th key={heading} className="px-4 py-2 font-semibold">
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {audit.map((row) => (
                  <tr key={row.id} className="border-t border-line">
                    <td className="px-4 py-2">{formatStamp(row.created_at)}</td>
                    <td className="px-4 py-2">{row.username}</td>
                    <td className="px-4 py-2">{row.action}</td>
                    <td className="px-4 py-2">
                      {row.entity_type} {row.entity_id.slice(0, 8)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {audit.length === 0 && <p className="px-4 py-4 text-sm text-slate-500">No administrative changes yet.</p>}
          </section>
        </>
      )}
    </div>
  );
}
