import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, Search } from "lucide-react";
import { projectStatusAPI } from "@/api/projectStatusClient";
import { Modal, Pagination, PageLoader } from "@/components/ui";
import { formatCurrency, formatMonth } from "@/utils/helpers";

export type BillStatusKey = "Paid" | "Partial" | "Unpaid";

const BADGE: Record<BillStatusKey, string> = {
  Paid: "badge-green",
  Partial: "badge-yellow",
  Unpaid: "badge-red",
};

const PAGE_SIZE = 20;

function csvCell(v: any) {
  const s = String(v ?? "");
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

interface ProjectBillsModalProps {
  open: boolean;
  onClose: () => void;
  project: { id: number; name: string } | null;
  status: BillStatusKey | null;
  // The Billing-page filters in effect (building, month, amount, search…),
  // WITHOUT project/status — those come from the clicked count.
  params: Record<string, any>;
}

export function ProjectBillsModal({
  open,
  onClose,
  project,
  status,
  params,
}: ProjectBillsModalProps) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    if (open) {
      setSearch("");
      setPage(1);
    }
  }, [open, project?.id, status]);

  const { data, isLoading } = useQuery({
    queryKey: ["project-status-bills", project?.id, status, params],
    queryFn: () =>
      projectStatusAPI
        .statusBills({ ...params, project: project!.id, status })
        .then((r) => r.data),
    enabled: open && !!project && !!status,
  });

  const rows: any[] = data?.results || [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) =>
      [r.unit_no, r.meter_no, r.allottee_name, r.mobile, r.building_name, r.bill_number].some(
        (v) => String(v ?? "").toLowerCase().includes(q),
      ),
    );
  }, [rows, search]);

  const sum = (key: string) => filtered.reduce((s, r) => s + Number(r[key] || 0), 0);
  const pageRows = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  const exportCsv = () => {
    const header = [
      "Unit", "Meter No", "Allottee", "Mobile", "Building", "Month",
      "Bill No", "Total", "Paid", "Due", "Status",
    ];
    const lines = filtered.map((r) => [
      r.unit_no, r.meter_no, r.allottee_name, r.mobile, r.building_name,
      formatMonth(r.billing_month), r.bill_number, r.total_amount,
      r.paid_amount, r.due_amount, r.status,
    ]);
    // BOM so Excel reads Bangla names correctly.
    const csv =
      "\uFEFF" + [header, ...lines].map((r) => r.map(csvCell).join(",")).join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(project?.name || "project").replace(/\s+/g, "_")}_${(status || "").toLowerCase()}_units.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={project && status ? `${project.name} — ${status} units` : "Units"}
      size="xl"
    >
      <div className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2 text-sm text-surface-500">
            {status && <span className={BADGE[status]}>{status}</span>}
            <span>
              <strong className="text-surface-800">{filtered.length}</strong> bill
              {filtered.length === 1 ? "" : "s"}
            </span>
            <span className="text-surface-300">·</span>
            <span>
              Total <strong className="text-surface-800">{formatCurrency(sum("total_amount"))}</strong>
            </span>
            <span>
              Paid <strong className="text-success-600">{formatCurrency(sum("paid_amount"))}</strong>
            </span>
            <span>
              Due <strong className="text-danger-600">{formatCurrency(sum("due_amount"))}</strong>
            </span>
          </div>
          <div className="flex gap-3">
            <div className="relative">
              <Search className="w-4 h-4 text-surface-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                className="input !pl-9 sm:w-64"
                placeholder="Search unit, meter, name, mobile"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </div>
            <button
              className="btn-secondary justify-center"
              onClick={exportCsv}
              disabled={filtered.length === 0}
              title="Download this list as CSV"
            >
              <Download className="w-4 h-4" /> CSV
            </button>
          </div>
        </div>

        {data?.truncated && (
          <p className="text-xs text-warning-600">
            Showing the first {rows.length} of {data.count} bills. Narrow the filters to see the rest.
          </p>
        )}

        {isLoading ? (
          <PageLoader />
        ) : filtered.length === 0 ? (
          <div className="py-10 text-center text-surface-400 text-sm">
            {rows.length === 0 ? "No bills with this status." : "No bills match your search."}
          </div>
        ) : (
          <>
            <div className="table-wrapper !shadow-none">
              <table className="table">
                <thead>
                  <tr>
                    <th>Unit</th>
                    <th>Meter No.</th>
                    <th>Allottee</th>
                    <th>Mobile</th>
                    <th>Building</th>
                    <th>Month</th>
                    <th className="text-right">Total</th>
                    <th className="text-right">Paid</th>
                    <th className="text-right">Due</th>
                  </tr>
                </thead>
                <tbody>
                  {pageRows.map((r) => (
                    <tr key={r.bill_id}>
                      <td className="font-medium text-surface-800">{r.unit_no}</td>
                      <td className="font-mono text-xs">{r.meter_no || "—"}</td>
                      <td className="text-sm text-surface-700">{r.allottee_name || "—"}</td>
                      <td className="font-mono text-xs">{r.mobile || "—"}</td>
                      <td className="text-sm text-surface-600">{r.building_name}</td>
                      <td className="text-sm text-surface-500 whitespace-nowrap">
                        {formatMonth(r.billing_month)}
                      </td>
                      <td className="text-right font-mono">{formatCurrency(r.total_amount)}</td>
                      <td className="text-right font-mono text-success-600">
                        {formatCurrency(r.paid_amount)}
                      </td>
                      <td className="text-right font-mono text-danger-600">
                        {formatCurrency(r.due_amount)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={page}
              count={filtered.length}
              pageSize={PAGE_SIZE}
              onChange={setPage}
            />
          </>
        )}

        <div className="flex justify-end pt-2 border-t border-surface-100">
          <button className="btn-secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </Modal>
  );
}