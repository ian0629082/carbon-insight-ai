import type { components } from "@/lib/api-types";

type Issue = components["schemas"]["ValidationIssue"];

const FIELD_LABEL: Record<string, string> = {
  record_id: "紀錄編號",
  date: "日期",
  company: "公司",
  site: "據點",
  department: "部門",
  activity_type: "活動類型",
  quantity: "數量",
  unit: "單位",
};

export function IssuesTable({ issues }: { issues: Issue[] }) {
  if (issues.length === 0) return null;
  return (
    <div className="overflow-x-auto rounded-md border border-rule bg-sheet">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">資料驗證錯誤</caption>
        <thead className="border-b border-rule text-ink-soft">
          <tr>
            <th className="px-4 py-2 font-medium">CSV 列</th>
            <th className="px-4 py-2 font-medium">紀錄編號</th>
            <th className="px-4 py-2 font-medium">欄位</th>
            <th className="px-4 py-2 font-medium">問題</th>
          </tr>
        </thead>
        <tbody>
          {issues.map((issue, index) => (
            <tr key={index} className="border-b border-rule-soft last:border-0">
              <td className="num px-4 py-2">{issue.row ?? "整個檔案"}</td>
              <td className="px-4 py-2">{issue.record_id == null ? "—" : String(issue.record_id)}</td>
              <td className="px-4 py-2">{FIELD_LABEL[issue.field] ?? issue.field}</td>
              <td className="px-4 py-2 text-error">{issue.message}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
