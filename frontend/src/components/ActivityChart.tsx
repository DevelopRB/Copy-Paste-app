import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ActivityPoint } from "../types";

export function ActivityChart({ series }: { series: ActivityPoint[] }) {
  return (
    <div className="h-72">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={series} barGap={2}>
          <CartesianGrid stroke="#e4e8ee" vertical={false} />
          <XAxis dataKey="date" tick={{ fontSize: 12, fill: "#64748b" }} />
          <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#64748b" }} />
          <Tooltip />
          <Legend />
          <Bar dataKey="added" name="Added" fill="#0f5c56" radius={[3, 3, 0, 0]} />
          <Bar dataKey="modified" name="Modified" fill="#334155" radius={[3, 3, 0, 0]} />
          <Bar dataKey="deleted" name="Deleted" fill="#b45309" radius={[3, 3, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
