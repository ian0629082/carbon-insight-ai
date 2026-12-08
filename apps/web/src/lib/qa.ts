/** Matches QARequest.question in the API. */
export const QUESTION_LENGTH = { min: 2, max: 300 } as const;

export const STATUS_LABEL = {
  answered: "有依據",
  partial: "部分有依據",
  not_found: "知識庫中查無依據",
} as const;
