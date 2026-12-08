"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import type { QAResponse } from "@/lib/api";
import { QUESTION_LENGTH } from "@/lib/qa";

import { askQuestion } from "./actions";
import { AnswerView } from "./answer-view";

/**
 * Question box, example questions and this visit's answers, newest first.
 * `examples` have recorded answers: they work without a model and do not use the daily limit.
 */
export function QaWorkbench({ examples }: { examples: string[] }) {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [answers, setAnswers] = useState<QAResponse[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function ask(text: string) {
    setQuestion(text);
    setError(null);
    startTransition(async () => {
      const result = await askQuestion(text);
      if (result.ok) {
        setAnswers((previous) => [result.data, ...previous.filter((a) => a.id !== result.data.id)]);
        router.refresh(); // the remaining daily quota changed
      } else {
        setError(result.error);
      }
    });
  }

  return (
    <div className="space-y-8">
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          ask(question);
        }}
      >
        <label htmlFor="question" className="block font-medium">
          你的問題
        </label>
        <textarea
          id="question"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              ask(question);
            }
          }}
          maxLength={QUESTION_LENGTH.max}
          rows={3}
          placeholder="例如：緊急發電機的排放屬於範疇幾？"
          className="w-full rounded-md border border-rule bg-sheet px-3 py-2"
        />
        <div className="flex flex-wrap items-center gap-4">
          <button
            type="submit"
            disabled={pending || question.trim().length < QUESTION_LENGTH.min}
            className="rounded-md bg-ink px-5 py-2 font-medium text-sheet disabled:cursor-not-allowed disabled:opacity-40"
          >
            {pending ? "正在查找並核對出處…" : "提問"}
          </button>
          <span className="num text-sm text-ink-soft">
            {question.length}／{QUESTION_LENGTH.max} 字，Ctrl＋Enter 送出
          </span>
        </div>
        {pending && <p className="text-sm text-ink-soft">需要先檢索文件、再核對每一句引用，通常要 10–30 秒。</p>}
      </form>

      {examples.length > 0 && (
        <section className="space-y-2">
          <h2 className="text-sm font-medium text-ink-soft">範例問題（預先錄好的回答，不占每日次數）</h2>
          <ul className="flex flex-wrap gap-2">
            {examples.map((example) => (
              <li key={example}>
                <button
                  type="button"
                  onClick={() => ask(example)}
                  disabled={pending}
                  className="rounded-full border border-rule bg-sheet px-3 py-1 text-sm hover:border-ink disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {example}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {error && (
        <p role="alert" className="rounded-md bg-error-bg px-4 py-3 text-error">
          {error}
        </p>
      )}

      {answers.length > 0 && (
        <div aria-live="polite" className="space-y-6">
          {answers.map((answer) => (
            <AnswerView key={answer.id} answer={answer} />
          ))}
        </div>
      )}
    </div>
  );
}
