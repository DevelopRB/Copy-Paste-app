import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { NasTabs } from "../components/NasTabs";
import { ActivityPill, PageHeader, StatusPill } from "../components/StatusBadge";
import { api, formatSize, formatStamp } from "../services/api";
import type { NasLocation, NasNode, NasNodePage } from "../types";

export function NasExplorerPage() {
  const [locations, setLocations] = useState<NasLocation[]>([]);
  const [nasId, setNasId] = useState("");
  const [crumbs, setCrumbs] = useState<{ id: string | null; name: string }[]>([{ id: null, name: "Root" }]);
  const [pageData, setPageData] = useState<NasNodePage | null>(null);
  const [page, setPage] = useState(1);
  const [includeMissing, setIncludeMissing] = useState(false);
  const [error, setError] = useState("");

  const parentId = crumbs[crumbs.length - 1]?.id;

  async function loadLocations() {
    const rows = await api<NasLocation[]>("/api/nas");
    setLocations(rows);
    if (!nasId && rows[0]) setNasId(rows[0].id);
  }

  async function loadChildren(nextPage = page) {
    if (!nasId) return;
    const params = new URLSearchParams({ page: String(nextPage), page_size: "50" });
    if (parentId) params.set("parent_id", parentId);
    if (includeMissing) params.set("include_missing", "true");
    const body = await api<NasNodePage>(`/api/nas/${nasId}/children?${params.toString()}`);
    setPageData(body);
    setError("");
  }

  useEffect(() => {
    loadLocations().catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    loadChildren().catch((err: Error) => setError(err.message));
  }, [nasId, parentId, page, includeMissing]);

  function openFolder(node: NasNode) {
    setPage(1);
    setCrumbs((current) => [...current, { id: node.id, name: node.name }]);
  }

  const totalPages = pageData ? Math.max(1, Math.ceil(pageData.total / pageData.page_size)) : 1;

  return (
    <div>
      <PageHeader
        title="NAS Folder Explorer"
        subtitle="Folders load one level at a time. The browser does not download the whole share."
      />
      <NasTabs />
      {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <select
          className="field max-w-xs"
          value={nasId}
          onChange={(event) => {
            setNasId(event.target.value);
            setCrumbs([{ id: null, name: "Root" }]);
            setPage(1);
          }}
        >
          {locations.map((location) => <option key={location.id} value={location.id}>{location.name}</option>)}
        </select>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={includeMissing} onChange={(event) => setIncludeMissing(event.target.checked)} />
          Show deleted items
        </label>
      </div>
      <div className="mb-3 flex flex-wrap gap-2 text-sm">
        {crumbs.map((crumb, index) => (
          <button
            key={`${crumb.id ?? "root"}-${index}`}
            className="text-pine"
            type="button"
            onClick={() => {
              setPage(1);
              setCrumbs(crumbs.slice(0, index + 1));
            }}
          >
            {crumb.name}
            {index < crumbs.length - 1 ? " /" : ""}
          </button>
        ))}
      </div>
      <div className="card overflow-x-auto">
        <table className="min-w-full text-left text-sm">
          <thead className="border-b border-line text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">Name</th>
              <th className="px-4 py-3">Path</th>
              <th className="px-4 py-3">Activity</th>
              <th className="px-4 py-3">Size</th>
              <th className="px-4 py-3">Availability</th>
              <th className="px-4 py-3">First detected</th>
            </tr>
          </thead>
          <tbody>
            {pageData?.items.map((node) => (
              <tr key={node.id} className="border-b border-line last:border-0">
                <td className="px-4 py-3">
                  {node.is_directory ? (
                    <button className="font-semibold text-pine" type="button" onClick={() => openFolder(node)}>{node.name}</button>
                  ) : (
                    <Link className="font-semibold text-pine" to={`/nas/files/${node.id}`}>{node.name}</Link>
                  )}
                </td>
                <td className="px-4 py-3 font-mono text-xs">{node.relative_path}</td>
                <td className="px-4 py-3">{node.last_activity ? <ActivityPill value={node.last_activity} /> : "—"}</td>
                <td className="px-4 py-3">{node.is_directory ? "—" : formatSize(node.size)}</td>
                <td className="px-4 py-3"><StatusPill value={node.available ? "available" : node.status} /></td>
                <td className="px-4 py-3">{formatStamp(node.first_seen_at)}</td>
              </tr>
            ))}
            {pageData && pageData.items.length === 0 && (
              <tr><td className="px-4 py-6 text-slate-500" colSpan={6}>This folder has no recorded items yet. Run a scan after the path is reachable.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex justify-end gap-2 text-sm">
        <button className="btn-ghost" type="button" disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>Previous</button>
        <span className="px-2 py-2">{page} / {totalPages}</span>
        <button className="btn-ghost" type="button" disabled={page >= totalPages} onClick={() => setPage((current) => current + 1)}>Next</button>
      </div>
    </div>
  );
}
