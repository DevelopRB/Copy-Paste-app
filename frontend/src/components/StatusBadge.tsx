import type { ReactNode } from "react";
import { activityLabel, recordLabel } from "../services/api";

export function PageHeader({ title, subtitle, action }: { title: string; subtitle: string; action?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-600">{subtitle}</p>
      </div>
      {action}
    </div>
  );
}

export function StatusPill({ value }: { value: string }) {
  const tone =
    value === "available" || value === "online" || value === "connected"
      ? "bg-emerald-50 text-emerald-800"
      : value === "deleted" || value === "offline" || value === "disconnected"
        ? "bg-rose-50 text-rose-800"
        : "bg-amber-50 text-amber-800";
  return <span className={`rounded-full px-2 py-0.5 text-xs font-semibold capitalize ${tone}`}>{value}</span>;
}

export function RecordPill({ value }: { value: string }) {
  const tone =
    value === "reconciled" ? "bg-amber-50 text-amber-900" : value === "delayed_upload" ? "bg-slate-100 text-slate-700" : "bg-teal-50 text-teal-900";
  return <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${tone}`}>{recordLabel(value)}</span>;
}

export function ActivityPill({ value }: { value: string }) {
  return <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700">{activityLabel(value)}</span>;
}

export function Notice({ children }: { children: ReactNode }) {
  return <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">{children}</div>;
}
