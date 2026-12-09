import Link from "next/link";

/** Where to start, by what the visitor has at hand. */
const STARTS = [
  {
    href: "/extractions",
    have: "有發票或帳單",
    examples: "電費單、瓦斯費帳單、加油發票；PDF 或手機照片都可以",
    then: "AI 讀出用量、期間與金額，你核對後就算出排放量",
    action: "上傳單據",
  },
  {
    href: "/import",
    have: "有整理好的用量表",
    examples: "每月用電度數、加油公升數，存在 Excel 或 CSV",
    then: "一次匯入多筆，逐列檢查後計算",
    action: "匯入表格",
  },
  {
    href: "/companies",
    have: "什麼都沒有，想先看看",
    examples: "示範企業已匯入的用電與燃料紀錄",
    then: "看排放量、範疇占比、每月趨勢，以及每個數字的計算來源",
    action: "看示範結果",
  },
  {
    href: "/qa",
    have: "有盤查規定的問題",
    examples: "例如：緊急發電機用的柴油算直接排放嗎？",
    then: "依環境部指引與 GHG Protocol 回答，附出處頁碼與原文",
    action: "提問",
  },
] as const;

export default function HomePage() {
  return (
    <div className="space-y-10">
      <header className="max-w-2xl space-y-3">
        <h1 className="text-[clamp(1.75rem,3.5vw,2.25rem)] leading-tight font-semibold tracking-tight">
          把用電、用油紀錄換算成碳排放量
        </h1>
        <p className="text-ink-soft">
          企業每年要盤查自己排放了多少溫室氣體：用了多少度電、燒了多少公升油，乘上主管機關公告的排放係數，就是排放量。這個系統幫你把單據變成數字、把數字變成排放量，而且每個結果都查得到來自哪張單據、用了哪個係數。
        </p>
      </header>
      <section className="space-y-3">
        <h2 className="text-lg font-semibold">從你手上有的東西開始</h2>
        <ul className="grid gap-4 sm:grid-cols-2">
          {STARTS.map((start) => (
            <li key={start.href}>
              <Link
                href={start.href}
                className="group flex h-full flex-col gap-2 rounded-md border border-rule bg-sheet px-5 py-5 hover:border-ink"
              >
                <span className="text-lg font-semibold">{start.have}</span>
                <span className="text-sm text-ink-soft">{start.examples}</span>
                <span className="text-sm">{start.then}</span>
                <span className="mt-auto pt-2 font-medium underline decoration-rule underline-offset-4 group-hover:decoration-ink">
                  {start.action} →
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
      <p className="max-w-2xl text-sm text-ink-soft">
        這是展示站：資料所有訪客共用，請勿上傳真實企業的單據或資料。計算結果僅供展示與初步分析，不代表正式盤查結果。
      </p>
    </div>
  );
}
