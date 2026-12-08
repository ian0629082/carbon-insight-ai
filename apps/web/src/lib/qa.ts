/** Matches QARequest.question in the API. */
export const QUESTION_LENGTH = { min: 2, max: 300 } as const;

/** Starting points for visitors; the knowledge base decides whether each one can be answered. */
export const EXAMPLE_QUESTIONS = [
  "緊急發電機的排放屬於範疇一還是範疇二？",
  "公務車用油要歸在哪一類排放源？",
  "外購電力的排放要怎麼計算？",
  "歐盟碳邊境調整機制（CBAM）的申報期限是什麼時候？",
] as const;

export const STATUS_LABEL = {
  answered: "有依據",
  partial: "部分有依據",
  not_found: "知識庫中查無依據",
} as const;
