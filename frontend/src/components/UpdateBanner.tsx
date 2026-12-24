import { useEffect, useState } from "react";
import { api } from "../services/api";
import { useAuth } from "../hooks/useAuth";

export interface UpdateInfo {
  current_version: string;
  latest_version: string;
  update_available: boolean;
  download_url: string;
  release_url: string;
  notes: string;
  packaged: boolean;
  error: string;
}

export function UpdateBanner() {
  const { user } = useAuth();
  const [info, setInfo] = useState<UpdateInfo | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const next = await api<UpdateInfo>("/api/updates");
        if (!cancelled) setInfo(next);
      } catch {
        if (!cancelled) setInfo(null);
      }
    }
    load();
    const timer = window.setInterval(load, 6 * 60 * 60 * 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  if (!info?.update_available) return null;

  async function install() {
    setBusy(true);
    setMessage("");
    try {
      const result = await api<{ status: string; message: string; download_url?: string }>("/api/updates/install", {
        method: "POST",
      });
      setMessage(result.message);
      if (result.download_url) window.open(result.download_url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "The update could not be started.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="border-b border-amber-200 bg-amber-50 px-6 py-3 text-sm text-amber-950">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p>
          Version {info.latest_version} is available. This computer is on {info.current_version}.
        </p>
        {user?.role === "admin" ? (
          <button className="btn-primary" onClick={install} disabled={busy}>
            {busy ? "Starting update…" : "Install update"}
          </button>
        ) : (
          <span>Ask an administrator to install it.</span>
        )}
      </div>
      {message && <p className="mt-2">{message}</p>}
    </div>
  );
}
