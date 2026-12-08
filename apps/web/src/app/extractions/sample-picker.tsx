"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import type { ExtractionSample } from "@/lib/api";

import { startSample } from "./actions";

export function SamplePicker({ samples }: { samples: ExtractionSample[] }) {
  const router = useRouter();
  const [chosen, setChosen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function run(key: string) {
    setChosen(key);
    setError(null);
    startTransition(async () => {
      const result = await startSample(key);
      if (result.ok) {
        router.push(`/extractions/${result.data.id}`);
      } else {
        setError(result.error);
      }
    });
  }

  return (
    <div className="space-y-3">
      <ul className="grid gap-3 sm:grid-cols-3">
        {samples.map((sample) => (
          <li key={sample.key} className="flex flex-col gap-3 rounded-md border border-rule bg-sheet px-4 py-4">
            <div className="flex-1 space-y-1">
              <p className="font-medium">{sample.title}</p>
              <p className="text-sm text-ink-soft">{sample.description}</p>
            </div>
            <button
              type="button"
              onClick={() => run(sample.key)}
              disabled={pending}
              className="self-start rounded-md border border-ink px-4 py-2 text-sm font-medium hover:bg-ink hover:text-sheet disabled:cursor-not-allowed disabled:opacity-40"
            >
              {pending && chosen === sample.key ? "準備中…" : "用這張試試"}
            </button>
          </li>
        ))}
      </ul>
      {error && (
        <p role="alert" className="rounded-md bg-error-bg px-4 py-3 text-error">
          {error}
        </p>
      )}
    </div>
  );
}
