"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

type Item = { href: string; label: string };

/**
 * Highlighting the current page needs the URL, which is only known at request time.
 * With Cache Components that read must sit inside <Suspense>; the prerendered shell
 * shows the same links without the highlight, then the active one streams in.
 */
export function MainNav({ items }: { items: readonly Item[] }) {
  return (
    <ul className="flex gap-4 md:flex-col md:gap-1">
      <Suspense fallback={items.map((item) => <NavItem key={item.href} item={item} active={false} />)}>
        <ActiveItems items={items} />
      </Suspense>
    </ul>
  );
}

function ActiveItems({ items }: { items: readonly Item[] }) {
  const pathname = usePathname();
  return items.map((item) => {
    // Whole path segments only: /import must not light up on /imports.
    const active = pathname === item.href || (item.href !== "/" && pathname.startsWith(`${item.href}/`));
    return <NavItem key={item.href} item={item} active={active} />;
  });
}

function NavItem({ item, active }: { item: Item; active: boolean }) {
  return (
    <li>
      <Link
        href={item.href}
        aria-current={active ? "page" : undefined}
        className={`block whitespace-nowrap py-1 text-[15px] md:border-l-2 md:py-1.5 md:pl-3 ${
          active ? "font-medium text-ink md:border-ink" : "text-ink-soft hover:text-ink md:border-transparent"
        }`}
      >
        {item.label}
      </Link>
    </li>
  );
}
