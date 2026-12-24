import { NavLink } from "react-router-dom";

const TABS = [
  { to: "/nas", label: "Locations", end: true },
  { to: "/nas/activity", label: "Activity", end: false },
  { to: "/nas/employees", label: "Employee Activity", end: false },
  { to: "/nas/explore", label: "Folder Explorer", end: false },
];

export function NasTabs() {
  return (
    <div className="mb-5 flex gap-2 border-b border-line">
      {TABS.map((tab) => (
        <NavLink
          key={tab.to}
          to={tab.to}
          end={tab.end}
          className={({ isActive }) =>
            `border-b-2 px-3 py-2 text-sm font-semibold ${isActive ? "border-pine text-pine" : "border-transparent text-slate-500"}`
          }
        >
          {tab.label}
        </NavLink>
      ))}
    </div>
  );
}
