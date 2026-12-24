import { NavLink, Navigate, Outlet, useNavigate } from "react-router-dom";
import {
  FileClock,
  FolderTree,
  HardDrive,
  LayoutDashboard,
  LogOut,
  MonitorSmartphone,
  ScrollText,
  Settings,
  TableProperties,
} from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import { UpdateBanner } from "../components/UpdateBanner";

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
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[240px_1fr]">
      <aside className="border-b border-line bg-white lg:min-h-screen lg:border-b-0 lg:border-r">
        <div className="flex items-center gap-3 px-5 py-5">
          <div className="grid h-9 w-9 place-items-center rounded-lg bg-pine text-sm font-bold text-white">FT</div>
          <div>
            <div className="text-sm font-bold leading-tight">File Tracking</div>
            <div className="text-xs text-slate-500">Operations audit</div>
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
      </aside>
      <div className="min-w-0">
        <UpdateBanner />
        <header className="flex items-center justify-between border-b border-line bg-white px-6 py-3">
          <p className="text-sm text-slate-500">Times are shown in this browser’s timezone. The server stores UTC.</p>
          <div className="flex items-center gap-3">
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
    </div>
  );
}
