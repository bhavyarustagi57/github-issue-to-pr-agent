import type { CSSProperties, ReactNode } from "react";

import { getLifecyclePresentation, type SemanticTone } from "../lib/design-system";

type IconName = "branch" | "check" | "code" | "dot" | "folder" | "issue" | "person" | "ring" | "stop" | "warning";

const paths: Record<IconName, ReactNode> = {
  branch: <><circle cx="6" cy="5" r="2"/><circle cx="18" cy="7" r="2"/><circle cx="6" cy="19" r="2"/><path d="M6 7v10M8 8c5 0 4-1 8-1M8 18c6 0 3-9 8-9"/></>,
  check: <path d="m5 12 4 4L19 6"/>,
  code: <><path d="m8 9-3 3 3 3M16 9l3 3-3 3M14 5l-4 14"/></>,
  dot: <circle cx="12" cy="12" r="3" fill="currentColor" stroke="none"/>,
  folder: <path d="M3.5 7.5h6l2-2h9v13h-17z"/>,
  issue: <><circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 17h.01"/></>,
  person: <><circle cx="12" cy="8" r="3"/><path d="M6 20c.5-4 2.5-6 6-6s5.5 2 6 6"/></>,
  ring: <circle cx="12" cy="12" r="7"/>,
  stop: <><circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/></>,
  warning: <><path d="M12 3 2.8 20h18.4z"/><path d="M12 9v4M12 17h.01"/></>,
};

export function Icon({ name, label, size = 20 }: { name: IconName; label?: string; size?: 16 | 20 | 24 }) {
  return <svg aria-hidden={label ? undefined : true} aria-label={label} className="ui-icon" height={size} role={label ? "img" : undefined} viewBox="0 0 24 24" width={size}>
    {paths[name]}
  </svg>;
}

export function StatusBadge({ children, tone = "neutral" }: { children: ReactNode; tone?: SemanticTone }) {
  return <span className="status-badge" data-tone={tone}><span aria-hidden="true" className="status-marker" />{children}</span>;
}

export function Notice({ children, title, tone = "informational", role }: {
  children: ReactNode; title: string; tone?: "informational" | "success" | "warning" | "error" | "blocked";
  role?: "alert" | "status";
}) {
  const icon = tone === "success" ? "check" : tone === "error" || tone === "blocked" || tone === "warning" ? "warning" : "ring";
  return <div className="ui-notice reveal-on-state" data-tone={tone} role={role ?? (tone === "error" || tone === "blocked" ? "alert" : "status")}>
    <Icon name={icon} size={20} />
    <div><strong>{title}</strong><div>{children}</div></div>
  </div>;
}

export function LoadingSkeleton({ label, lines = 3 }: { label: string; lines?: number }) {
  return <div aria-busy="true" className="loading-skeleton" role="status">
    <span className="visually-hidden">{label}</span>
    {Array.from({ length: lines }, (_, index) => <span aria-hidden="true" key={index} style={{ "--skeleton-index": index } as CSSProperties} />)}
  </div>;
}

export function LifecycleStrip({ state, meta, technical = true }: { state: string; meta?: ReactNode; technical?: boolean }) {
  const presentation = getLifecyclePresentation(state);
  if (!presentation) return <div className="lifecycle-strip" data-tone="neutral" role="status"><strong>{state}</strong>{meta ? <small>{meta}</small> : null}</div>;
  return <div className="lifecycle-strip reveal-on-state" data-activity={presentation.activity} data-tone={presentation.tone} key={state} role="status">
    <span className="lifecycle-marker"><Icon name={presentation.marker} size={20} /></span>
    <div>{technical ? <code>{state}</code> : null}<strong>{presentation.label}</strong><p>{presentation.primary}</p>{meta ? <small>{meta}</small> : null}</div>
  </div>;
}
