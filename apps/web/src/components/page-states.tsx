import Link from "next/link";

export function PageTitle({ children, lead }: { children: React.ReactNode; lead?: React.ReactNode }) {
  return (
    <header className="max-w-2xl space-y-2">
      <h1 className="text-[clamp(1.6rem,3vw,2rem)] leading-tight font-semibold tracking-tight">{children}</h1>
      {lead && <p className="text-ink-soft">{lead}</p>}
    </header>
  );
}

export function Loading({ label }: { label: string }) {
  return (
    <p role="status" className="text-ink-soft">
      {label}
    </p>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <p role="alert" className="rounded-md bg-error-bg px-4 py-3 text-error">
      {message}
    </p>
  );
}

export function EmptyNote({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-rule bg-sheet px-6 py-8">
      {children}
      <Link href="/import" className="mt-3 inline-block font-medium underline underline-offset-4">
        前往匯入資料
      </Link>
    </div>
  );
}
