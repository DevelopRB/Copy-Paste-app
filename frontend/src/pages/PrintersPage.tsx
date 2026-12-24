import { FormEvent, useEffect, useState } from "react";
import { PageHeader, StatusPill } from "../components/StatusBadge";
import { useAuth } from "../hooks/useAuth";
import { useLiveRefresh } from "../hooks/useLiveRefresh";
import { api } from "../services/api";
import type { Agent, Folder, Printer } from "../types";

export function PrintersPage() {
  const { user } = useAuth();
  const admin = user?.role === "admin";
  const [printers, setPrinters] = useState<Printer[]>([]);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [folderPath, setFolderPath] = useState("");
  const [printerId, setPrinterId] = useState("");
  const [agentId, setAgentId] = useState("");
  const [recursive, setRecursive] = useState(false);

  async function load() {
    const [printerRows, folderRows, agentRows] = await Promise.all([
      api<Printer[]>("/api/printers"),
      api<Folder[]>("/api/folders"),
      api<Agent[]>("/api/agents"),
    ]);
    setPrinters(printerRows);
    setFolders(folderRows);
    setAgents(agentRows);
    if (!printerId && printerRows[0]) setPrinterId(printerRows[0].id);
  }

  useEffect(() => {
    load().catch((err: Error) => setError(err.message));
  }, []);

  useLiveRefresh(() => {
    load().catch((err: Error) => setError(err.message));
  });

  async function addPrinter(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api("/api/printers", { method: "POST", body: JSON.stringify({ name, description, is_active: true }) });
      setName("");
      setDescription("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add printer");
    }
  }

  async function addFolder(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api("/api/folders", {
        method: "POST",
        body: JSON.stringify({
          printer_id: printerId,
          agent_id: agentId || null,
          path: folderPath,
          recursive,
          enabled: true,
        }),
      });
      setFolderPath("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add folder");
    }
  }

  async function toggleFolder(folder: Folder) {
    await api(`/api/folders/${folder.id}`, { method: "PUT", body: JSON.stringify({ enabled: !folder.enabled }) });
    await load();
  }

  async function removeFolder(folder: Folder) {
    await api(`/api/folders/${folder.id}`, { method: "DELETE" });
    await load();
  }

  async function removePrinter(printer: Printer) {
    await api(`/api/printers/${printer.id}`, { method: "DELETE" });
    await load();
  }

  return (
    <div>
      <PageHeader
        title="Printers and folders"
        subtitle="A printer can have several folders, and one computer can host several printers. Disabling a folder tells that computer’s agent to stop watching it."
      />
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      {admin && (
        <div className="mb-4 grid gap-4 lg:grid-cols-2">
          <form onSubmit={addPrinter} className="card space-y-3 p-4">
            <h2 className="font-semibold">Add printer</h2>
            <input className="field" placeholder="Printer 1" value={name} onChange={(e) => setName(e.target.value)} required />
            <input className="field" placeholder="Description" value={description} onChange={(e) => setDescription(e.target.value)} />
            <button className="btn-primary">Save printer</button>
          </form>
          <form onSubmit={addFolder} className="card space-y-3 p-4">
            <h2 className="font-semibold">Assign folder</h2>
            <select className="field" value={printerId} onChange={(e) => setPrinterId(e.target.value)} required>
              <option value="">Choose printer</option>
              {printers.filter((printer) => printer.is_active).map((printer) => (
                <option key={printer.id} value={printer.id}>
                  {printer.name}
                </option>
              ))}
            </select>
            <select className="field" value={agentId} onChange={(e) => setAgentId(e.target.value)}>
              <option value="">Agent picks this up when it reports the path</option>
              {agents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.computer_name} ({agent.windows_username})
                </option>
              ))}
            </select>
            <input className="field" placeholder="C:\Users\Rahul\Desktop\Printer 1" value={folderPath} onChange={(e) => setFolderPath(e.target.value)} required />
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={recursive} onChange={(e) => setRecursive(e.target.checked)} />
              Include subfolders
            </label>
            <button className="btn-primary">Save folder</button>
          </form>
        </div>
      )}
      <div className="grid gap-4">
        {printers.map((printer) => (
          <section key={printer.id} className="card p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h2 className="text-lg font-semibold">{printer.name}</h2>
                <p className="text-sm text-slate-500">{printer.description || "No description"}</p>
              </div>
              <div className="flex items-center gap-2">
                <StatusPill value={printer.is_active ? "available" : "deleted"} />
                {admin && printer.is_active && (
                  <button className="btn-ghost" onClick={() => removePrinter(printer)}>
                    Retire
                  </button>
                )}
              </div>
            </div>
            <ul className="mt-3 divide-y divide-line">
              {folders
                .filter((folder) => folder.printer_id === printer.id)
                .map((folder) => (
                  <li key={folder.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                    <div>
                      <div className="font-medium">{folder.path}</div>
                      <div className="text-slate-500">
                        Agent {folder.agent_computer || "unassigned"}
                        {folder.agent_username ? ` · ${folder.agent_username}` : ""} · {folder.recursive ? "Subfolders on" : "This folder only"}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusPill value={folder.enabled ? "online" : "offline"} />
                      <span className="text-xs text-slate-500">
                        {folder.path_available == null ? "Path not checked" : folder.path_available ? "Path present" : "Path missing"}
                      </span>
                      {admin && (
                        <>
                          <button className="btn-ghost" onClick={() => toggleFolder(folder)}>
                            {folder.enabled ? "Disable" : "Enable"}
                          </button>
                          <button className="btn-ghost" onClick={() => removeFolder(folder)}>
                            Remove
                          </button>
                        </>
                      )}
                    </div>
                  </li>
                ))}
              {folders.filter((folder) => folder.printer_id === printer.id).length === 0 && (
                <li className="py-3 text-sm text-slate-500">No folders assigned yet. The agent will create one when it reports this printer name.</li>
              )}
            </ul>
          </section>
        ))}
        {printers.length === 0 && <p className="text-sm text-slate-500">No printers yet.</p>}
      </div>
    </div>
  );
}
