import type { Metadata } from "next";

import { PageTitle } from "@/components/page-states";

import { DeidentifyWorkbench } from "./workbench";

export const metadata: Metadata = { title: "去識別匯出" };

export default function DeidentifyPage() {
  return (
    <div className="space-y-10">
      <PageTitle
        lead={
          <>
            把含有姓名、電話、帳單號碼的活動資料，轉成可以交給外部顧問或測試使用的 CSV。
            處理過程不寫入資料庫；但檔案仍會傳到伺服器處理，公開展示站請勿上傳真實的企業資料。
          </>
        }
      >
        去識別匯出
      </PageTitle>
      <DeidentifyWorkbench />
    </div>
  );
}
