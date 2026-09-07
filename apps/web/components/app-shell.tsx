"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

const navigation = [
  { href: "/", label: "Dashboard" },
  { href: "/workspace", label: "Workspace" },
] as const;

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="app-shell">
      <header className="topbar">
        <Link className="brand" href="/" aria-label="Issue to PR home">
          <span className="brand-mark" aria-hidden="true" />
          <span className="brand-long">Issue → PR Engineering Agent</span>
          <span aria-hidden="true" className="brand-short">Issue → PR</span>
        </Link>
        <nav className="primary-nav" aria-label="Primary navigation">
          {navigation.map((item) => (
            <Link aria-current={pathname === item.href ? "page" : undefined} className="nav-link" data-active={pathname === item.href} href={item.href} key={item.href}>
              {item.label}
            </Link>
          ))}
        </nav>
      </header>
      <div className="app-content">{children}</div>
    </div>
  );
}
