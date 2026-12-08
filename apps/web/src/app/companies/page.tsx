import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { EmptyNote, ErrorNote, Loading, PageTitle } from "@/components/page-states";
import { ApiError, api } from "@/lib/api";

export const metadata: Metadata = { title: "排放儀表板" };

export default function CompaniesPage() {
  return (
    <div className="space-y-8">
      <PageTitle lead="選擇一家公司，查看已匯入資料的排放量、趨勢與計算來源。">排放儀表板</PageTitle>
      <Suspense fallback={<Loading label="正在讀取公司清單…" />}>
        <CompanyList />
      </Suspense>
    </div>
  );
}

async function CompanyList() {
  let companies;
  try {
    companies = await api.companies();
  } catch (error) {
    return <ErrorNote message={error instanceof ApiError ? error.message : "無法讀取公司清單。"} />;
  }
  if (companies.length === 0) {
    return (
      <EmptyNote>
        <p>資料庫裡還沒有任何活動資料。</p>
      </EmptyNote>
    );
  }
  return (
    <ul className="divide-y divide-rule-soft rounded-md border border-rule bg-sheet">
      {companies.map((company) => (
        <li key={company.id}>
          <Link
            href={`/companies/${company.id}`}
            className="flex items-baseline justify-between gap-4 px-5 py-4 hover:bg-paper"
          >
            <span className="font-medium">{company.name}</span>
            <span className="num text-sm text-ink-soft">{company.record_count} 筆活動資料</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
