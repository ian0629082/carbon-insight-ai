"use client";

import { useRouter } from "next/navigation";
import { useId, useState, useTransition } from "react";

import { uploadBill } from "./actions";

export function BillUploader({ disabled = false }: { disabled?: boolean }) {
  const id = useId();
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function submit() {
    if (!file) return;
    startTransition(async () => {
      const form = new FormData();
      form.set("file", file);
      const result = await uploadBill(form);
      if (result.ok) {
        router.push(`/extractions/${result.data.id}`);
      } else {
        setError(result.error);
      }
    });
  }

  return (
    <div className="space-y-4">
      <label
        htmlFor={id}
        className="flex cursor-pointer flex-col gap-1 rounded-md border border-dashed border-rule bg-sheet px-5 py-6 hover:border-ink-soft has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-50 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-focus"
      >
        <span className="font-medium">{file ? file.name : "選擇單據檔案"}</span>
        <span className="text-sm text-ink-soft">
          {file
            ? `${(file.size / 1024).toFixed(0)} KB，點擊可換一個檔案`
            : "電費單、瓦斯費帳單、加油發票或月結對帳單；PDF 或照片（PNG、JPEG、WebP），5 MB 以內"}
        </span>
        <input
          id={id}
          type="file"
          accept="application/pdf,image/png,image/jpeg,image/webp"
          className="sr-only"
          disabled={pending || disabled}
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null);
            setError(null);
          }}
        />
      </label>
      <button
        type="button"
        onClick={submit}
        disabled={!file || pending || disabled}
        className="rounded-md bg-ink px-5 py-2.5 font-medium text-sheet hover:bg-ink/90 disabled:cursor-not-allowed disabled:opacity-40"
      >
        {pending ? "上傳中…" : "上傳並開始抽取"}
      </button>
      {error && (
        <p role="alert" className="rounded-md bg-error-bg px-4 py-3 text-error">
          {error}
        </p>
      )}
    </div>
  );
}
