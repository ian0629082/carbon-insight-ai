# 法規問答評估報告

- 模型：gpt-6-luna；embedding：text-embedding-3-small；prompt：qa-rewrite/v2+qa-answer/v1
- 產生時間：2026-12-09T06:16:49+00:00；每題交給模型 6 段
- 估計費用（完整跑一次，含快取題）：US$0.0266（39 題取自快取）

標準答案以「文件＋PDF 頁碼」標註，由 Claude 對照原文標記；其中 10／39 題經人工複核（`reviewed_by_human: true`），其餘尚未複核。真實問題取自環境部盤查登錄作業問答集；問答集本身不在知識庫中。

## 指標

| 群組 | 題數（可答／不可答） | Recall@1 | Recall@3 | Recall@6 | 不改寫 Recall@6 | 引用正確率 | 拒答率 | 錯誤拒答率 | 部分回答 |
|---|---|---|---|---|---|---|---|---|---|
| 全部 | 30／9 | 40% | 73% | 77% | 80% | 56%（52 個） | 89% | 0% | 20% |
| 真實問題 | 15／3 | 47% | 73% | 80% | 80% | 55%（22 個） | 67% | 0% | 33% |
| 補充問題 | 15／6 | 33% | 73% | 73% | 80% | 57%（30 個） | 100% | 0% | 7% |
| 中文 | 25／8 | 40% | 76% | 80% | 80% | 54%（41 個） | 88% | 0% | 20% |
| 英文 | 5／1 | 40% | 60% | 60% | 80% | 64%（11 個） | 100% | 0% | 20% |

- **Recall@k**：可答題中，交給模型的前 k 段有任一段落在標準答案頁。
- **不改寫 Recall@6**：只用原始問題檢索（不經 LLM 改寫查詢）的對照組。
- **引用正確率**：通過逐字核對的引用中，落在標準答案頁的比例；落在其他頁不一定是錯，但代表依據和標註不同。
- **拒答率**：不可答題回答「查無依據」的比例；**錯誤拒答率**：可答題回答「查無依據」的比例。

## 逐題結果

| 題號 | 來源 | 可答 | 狀態 | 首個命中 | 不改寫命中 | 引用（命中／總數） | 問題 |
|---|---|---|---|---|---|---|---|
| s01 | 真實 | 是 | 有依據 | 1 | 是 | 1／1 | 若事業屬應盤查登錄及查驗溫室氣體排放量之排放源，應於何時完成盤查登錄及查驗作業？ |
| s02 | 真實 | 是 | 有依據 | 1 | 是 | 1／1 | 事業因天災或其他不可抗力事由，未能於期限內完成盤查登錄或查驗作業時，該如何處理？ |
| s03 | 真實 | 是 | 有依據 | 1 | 是 | 1／1 | 依據 ISO 規範，組織邊界可為一組織、廠或整個公司；執行環境部溫室氣體盤查登錄時，可以採用 ISO 規範的邊界設定嗎？ |
| s04 | 真實 | 是 | 有依據 | 1 | 是 | 1／1 | 填寫排放源編碼時，是否須與固定污染源操作許可證上的編碼一致？ |
| s05 | 真實 | 是 | 有依據 | 1 | 是 | 1／1 | 同一排放源有兩筆資料來源時，應以哪一種數據來源為基準計算溫室氣體排放量？ |
| s06 | 真實 | 是 | 部分 | 4 | 是 | 2／4 | 排放量計算方式包含排放係數法、質量平衡法、直接監測法，各自的計算方法及規範為何？ |
| s07 | 真實 | 是 | 部分 | 1 | 是 | 2／2 | 事業完成盤查登錄時，經濟部能源署尚未公告該年度的電力排碳係數，應以哪一年度的係數計算？日後公告後是否須更新清冊與報告書？ |
| s08 | 真實 | 是 | 有依據 | 2 | 是 | 0／1 | 非來自公用售電業的外購電力，以及外購蒸汽，排放係數應如何引用？ |
| s09 | 真實 | 是 | 有依據 | 未命中 | 否 | 0／1 | 若廠內有汽電共生設備，電力及蒸汽的排放係數有什麼規範？ |
| s10 | 真實 | 是 | 有依據 | 1 | 是 | 0／1 | 排放量計算所使用的溫暖化潛勢（GWP）應採用哪一版本的數值？ |
| s11 | 真實 | 是 | 部分 | 未命中 | 否 | 0／1 | 目前是否仍可採用簡易量化方式計算溫室氣體排放量？ |
| s12 | 真實 | 是 | 部分 | 2 | 是 | 1／3 | 若事業的外購電力來自再生能源，應如何執行盤查登錄作業？ |
| s13 | 真實 | 是 | 部分 | 未命中 | 否 | 0／1 | 溫室氣體排放量計算的小數位數規定為何？ |
| s14 | 真實 | 是 | 有依據 | 2 | 是 | 1／2 | 有關查驗作業，是否有針對查驗人員的相關規定？ |
| s15 | 真實 | 是 | 有依據 | 3 | 是 | 1／1 | 甲烷的 GWP 區分為甲烷及石化甲烷，燃料燃燒產生的甲烷該採用哪一個？ |
| s16 | 真實 | 否 | 查無依據 | — | — | — | 醫學評鑑有時評定為「準醫學中心」，請問準醫學中心是否須納入辦理盤查作業？ |
| s17 | 真實 | 否 | 查無依據 | — | — | — | 在事業溫室氣體排放量資訊平台上，一定要使用台灣電力公司用電資訊的嫁接功能嗎？ |
| s18 | 真實 | 否 | 部分 ⚠ | — | — | 0／1 | 若事業擁有多間分公司、分店，是否需各自進行盤查登錄作業？ |
| a01 | 補充 | 是 | 有依據 | 2 | 是 | 1／2 | 緊急發電機的排放屬於範疇一還是範疇二？ |
| a02 | 補充 | 是 | 有依據 | 未命中 | 否 | 0／2 | 公務車用油要歸在哪一類排放源？ |
| a03 | 補充 | 是 | 有依據 | 2 | 是 | 1／1 | 冷氣機的冷媒逸散屬於哪一類排放源？ |
| a04 | 補充 | 是 | 有依據 | 2 | 是 | 1／4 | 燃料燃燒產生的溫室氣體排放量要怎麼計算？ |
| a05 | 補充 | 是 | 有依據 | 1 | 是 | 1／1 | 實驗室檢測的熱值是高位熱值，要怎麼換算成低位熱值？ |
| a06 | 補充 | 是 | 有依據 | 1 | 是 | 1／1 | 車用汽油在移動燃燒的 CO2 排放係數是多少 kg/TJ？ |
| a07 | 補充 | 是 | 有依據 | 2 | 是 | 1／1 | 甲烷和氧化亞氮的溫暖化潛勢各是多少？ |
| a08 | 補充 | 是 | 有依據 | 2 | 是 | 1／2 | 外購電力的排放量要怎麼計算？ |
| a09 | 補充 | 是 | 有依據 | 1 | 是 | 3／3 | 營運控制法與財務控制法有什麼差別？ |
| a10 | 補充 | 是 | 有依據 | 未命中 | 否 | 0／2 | GHG Protocol 對範疇二的定義是什麼？ |
| a11 | 補充 | 是 | 有依據 | 1 | 是 | 2／2 | What is the difference between operational control and financial control? |
| a12 | 補充 | 是 | 有依據 | 1 | 是 | 2／2 | Is reporting Scope 3 emissions required under the GHG Protocol Corporate Standard? |
| a13 | 補充 | 是 | 有依據 | 未命中 | 是 | 0／1 | What are the two approaches for consolidating GHG emissions at the corporate level? |
| a14 | 補充 | 是 | 部分 | 2 | 是 | 3／4 | When should a company recalculate its base year emissions? |
| a15 | 補充 | 是 | 有依據 | 未命中 | 否 | 0／2 | What are examples of Scope 1 direct emissions? |
| u01 | 補充 | 否 | 查無依據 | — | — | — | 歐盟碳邊境調整機制（CBAM）的申報期限是什麼時候？ |
| u02 | 補充 | 否 | 查無依據 | — | — | — | 台灣碳費的一般費率是每公噸多少元？ |
| u03 | 補充 | 否 | 查無依據 | — | — | — | 2025 年台電高壓用電的平均電價是每度多少錢？ |
| u04 | 補充 | 否 | 查無依據 | — | — | — | What was the average EU ETS allowance price in 2026? |
| u05 | 補充 | 否 | 查無依據 | — | — | — | 企業要怎麼向 SBTi 提交科學基礎減量目標？ |
| u06 | 補充 | 否 | 查無依據 | — | — | — | 一張國家再生能源憑證（T-REC）的市場價格大約是多少？ |

## 需要檢視的題目

- **s18（overanswered）** 若事業擁有多間分公司、分店，是否需各自進行盤查登錄作業？
  - 回答：不能僅依「分公司、分店」判定是否都要各自盤查登錄；盤查邊界依目的事業主管機關核准設立、登記或營運的邊界設定。若各據點有不同工廠登記或商工登記，應依各自邊界盤查；同一地址有不同登記者也須分別盤查並區分排放源。[1] 段落未明確說明所有分公司、分店是否都必須各自登錄。
  - 檢索到：moenv-inventory-guideline-113 p16、moenv-inventory-guideline-113 p46、moenv-inventory-guideline-113 p13-14、moenv-inventory-guideline-113 p41、moenv-inventory-guideline-113 p7-8、moenv-inventory-guideline-113 p56
- **s09（檢索未命中）** 若廠內有汽電共生設備，電力及蒸汽的排放係數有什麼規範？
  - 檢索到：moenv-inventory-guideline-113 p64-65、moenv-inventory-guideline-113 p22-23、moenv-factors-113-pdf p13-14、moenv-inventory-guideline-113 p118-119、moenv-factors-113-pdf p4、ghg-protocol-corporate-2004 p89
- **s11（檢索未命中）** 目前是否仍可採用簡易量化方式計算溫室氣體排放量？
  - 檢索到：moenv-inventory-guideline-113 p32-34、ghg-protocol-corporate-2004 p43-44、moenv-inventory-guideline-113 p122-124、ghg-protocol-corporate-2004 p9、moenv-inventory-guideline-113 p25-27、ghg-protocol-corporate-2004 p44
- **s13（檢索未命中）** 溫室氣體排放量計算的小數位數規定為何？
  - 檢索到：moenv-inventory-guideline-113 p122-124、moenv-inventory-guideline-113 p68-69、moenv-inventory-guideline-113 p116-118、moenv-inventory-guideline-113 p120-121、moenv-factors-113-pdf p27-28、ghg-protocol-corporate-2004 p9
- **a02（檢索未命中）** 公務車用油要歸在哪一類排放源？
  - 檢索到：moenv-factors-113-pdf p7、moenv-factors-113-pdf p7、moenv-factors-113-pdf p4-5、ghg-protocol-corporate-2004 p95、ghg-protocol-corporate-2004 p94、ghg-protocol-corporate-2004 p93-94
- **a10（檢索未命中）** GHG Protocol 對範疇二的定義是什麼？
  - 檢索到：ghg-protocol-corporate-2004 p103、ghg-protocol-corporate-2004 p100-101、moenv-inventory-guideline-113 p17-18、ghg-protocol-corporate-2004 p29、ghg-protocol-corporate-2004 p100、moenv-inventory-guideline-113 p111-112
- **a13（檢索未命中）** What are the two approaches for consolidating GHG emissions at the corporate level?
  - 檢索到：ghg-protocol-corporate-2004 p48、moenv-inventory-guideline-113 p95-97、ghg-protocol-corporate-2004 p22、moenv-inventory-guideline-113 p129-131、ghg-protocol-corporate-2004 p22、moenv-inventory-guideline-113 p118-119
- **a15（檢索未命中）** What are examples of Scope 1 direct emissions?
  - 檢索到：ghg-protocol-corporate-2004 p28-29、ghg-protocol-corporate-2004 p29、ghg-protocol-corporate-2004 p93-94、ghg-protocol-corporate-2004 p95、ghg-protocol-corporate-2004 p94、ghg-protocol-corporate-2004 p30-31
