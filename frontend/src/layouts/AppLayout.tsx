import { useEffect, useState } from "react";
import { NavLink, Navigate, Outlet, useNavigate } from "react-router-dom";
import {
  FileClock,
  FolderTree,
  HardDrive,
  LayoutDashboard,
  LogOut,
  MonitorSmartphone,
  RefreshCw,
  ScrollText,
  Settings,
  TableProperties,
} from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import { UpdateBanner } from "../components/UpdateBanner";
import { UpdateDialog } from "../components/UpdateDialog";
import { api } from "../services/api";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/nas", label: "NAS Monitoring", icon: HardDrive, end: false },
  { to: "/nas/employees", label: "Employee Activity", icon: TableProperties, end: false },
  { to: "/activity", label: "File Activity", icon: TableProperties, end: true },
  { to: "/history", label: "File History", icon: FileClock, end: false },
  { to: "/printers", label: "Printers & Folders", icon: FolderTree, end: false },
  { to: "/agents", label: "Monitoring Agents", icon: MonitorSmartphone, end: false },
  { to: "/reports", label: "Reports & Exports", icon: ScrollText, end: false },
  { to: "/settings", label: "Settings", icon: Settings, end: false },
];

export function RequireAuth() {
  const { user, loading } = useAuth();
  if (loading) {
    return <div className="grid min-h-screen place-items-center text-sm text-slate-500">Loading session…</div>;
  }
  if (!user) return <Navigate to="/login" replace />;
  return <Outlet />;
}

export function AppLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [version, setVersion] = useState("");
  const [updateOpen, setUpdateOpen] = useState(false);

  useEffect(() => {
    fetch("/health")
      .then((response) => response.json())
      .then((body: { version?: string }) => setVersion(body.version || ""))
      .catch(() => setVersion(""));
    api<{ current_version: string }>("/api/updates")
      .then((info) => {
        if (info.current_version) setVersion(info.current_version);
      })
      .catch(() => undefined);
  }, []);

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[240px_1fr]">
      <aside className="border-b border-line bg-white lg:flex lg:min-h-screen lg:flex-col lg:border-b-0 lg:border-r">
        <div className="flex items-center gap-3 px-5 py-5">
          <div className="grid h-9 w-9 place-items-center rounded-lg bg-pine text-sm font-bold text-white">FT</div>
          <div>
            <div className="text-sm font-bold leading-tight">File Tracking</div>
            <div className="text-xs text-slate-500">Operations audit</div>
            <div className="text-xs font-semibold text-pine">Version {version || "…"}</div>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 lg:block lg:space-y-1 lg:px-3">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium ${
                  isActive ? "bg-mist text-pine" : "text-slate-600 hover:bg-mist"
                }`
              }
            >
              <item.icon size={16} />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto hidden border-t border-line px-4 py-4 lg:block">
          <p className="text-xs text-slate-500">Running version {version || "…"}</p>
          <button className="btn-ghost mt-2 w-full" onClick={() => setUpdateOpen(true)}>
            <RefreshCw size={16} />
            Check for updates
          </button>
        </div>
      </aside>
      <div className="min-w-0">
        <UpdateBanner />
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-white px-6 py-3">
          <div>
            <p className="text-sm text-slate-500">Times are shown in this browser’s timezone. The server stores UTC.</p>
            <p className="text-xs font-semibold text-pine lg:hidden">Version {version || "…"}</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button className="btn-ghost" onClick={() => setUpdateOpen(true)}>
              <RefreshCw size={16} />
              Check for updates
            </button>
            <div className="text-right">
              <div className="text-sm font-semibold">{user?.full_name || user?.username}</div>
              <div className="text-xs uppercase tracking-wide text-slate-500">{user?.role}</div>
            </div>
            <button
              className="btn-ghost"
              onClick={() => {
                logout();
                navigate("/login");
              }}
            >
              <LogOut size={16} />
              Sign out
            </button>
          </div>
        </header>
        <main className="px-4 py-6 sm:px-6">
          <Outlet />
        </main>
      </div>
      <UpdateDialog open={updateOpen} onClose={() => setUpdateOpen(false)} />
    </div>
  );
}
