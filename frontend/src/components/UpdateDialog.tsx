import { useEffect, useState } from "react";
import { api } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import type { UpdateInfo } from "./UpdateBanner";

export function UpdateDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { user } = useAuth();
  const [info, setInfo] = useState<UpdateInfo | null>(null);
  const [checking, setChecking] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function check() {
    setChecking(true);
    setError("");
    setMessage("");
    try {
      setInfo(await api<UpdateInfo>("/api/updates"));
    } catch (err) {
      setInfo(null);
      setError(err instanceof Error ? err.message : "Could not check for updates.");
    } finally {
      setChecking(false);
    }
  }

  useEffect(() => {
    if (!open) return;
    void check();
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  if (!open) return null;

  async function install() {
    setInstalling(true);
    setMessage("");
    setError("");
    try {
      const result = await api<{ message: string; download_url?: string }>("/api/updates/install", { method: "POST" });
      setMessage(result.message);
      if (result.download_url) window.open(result.download_url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof Error ? err.message : "The update could not be started.");
    } finally {
      setInstalling(false);
    }
  }

  const current = info?.current_version || "…";
  const latest = info?.latest_version || "";

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-ink/40 px-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="update-dialog-title"
        className="card w-full max-w-md p-5"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id="update-dialog-title" className="text-lg font-semibold">
          Check for updates
        </h2>
        <p className="mt-2 text-sm text-slate-700">This computer is running version {current}.</p>
        {checking && <p className="mt-3 text-sm text-slate-500">Checking GitHub for a newer release…</p>}
        {!checking && info?.error && <p className="mt-3 text-sm text-rose-700">{info.error}</p>}
        {!checking && info && !info.error && info.update_available && (
          <p className="mt-3 text-sm text-slate-700">Version {latest} is available.</p>
        )}
        {!checking && info && !info.error && !info.update_available && (
          <p className="mt-3 text-sm text-slate-700">
            No newer release is available.
            {latest ? ` GitHub reports version ${latest}.` : ""}
          </p>
        )}
        {info?.notes && info.update_available && (
          <p className="mt-3 max-h-28 overflow-auto whitespace-pre-wrap text-sm text-slate-600">{info.notes}</p>
        )}
        {error && <p className="mt-3 text-sm text-rose-700">{error}</p>}
        {message && <p className="mt-3 text-sm text-slate-700">{message}</p>}
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <button className="btn-ghost" onClick={() => void check()} disabled={checking || installing}>
            {checking ? "Checking…" : "Check again"}
          </button>
          {user?.role === "admin" && info?.update_available && (
            <button className="btn-primary" onClick={() => void install()} disabled={installing || checking}>
              {installing ? "Starting update…" : "Install update"}
            </button>
          )}
          {user?.role !== "admin" && info?.update_available && (
            <span className="self-center text-sm text-slate-600">Ask an administrator to install it.</span>
          )}
          <button className="btn-ghost" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
