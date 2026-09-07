import Link from "next/link";

import { PlatformStatus } from "../components/platform-status";

export default function DashboardPage() {
  return (
    <main className="page">
      <header className="page-header">
        <div>
          <p className="eyebrow">Issue-to-PR engineering workspace</p>
          <h1>From bounded issue to reviewed pull request.</h1>
          <p className="lede">
            Connect an authorized repository, freeze an exact base, inspect the plan and sandbox
            evidence, then approve and publish the verified artifact through a separate action.
          </p>
          <div className="hero-actions"><Link className="primary-button oauth-link" href="/workspace">Open workspace</Link><a className="secondary-button oauth-link" href="#platform-status-title">Check platform status</a></div>
        </div>
        <span className="phase-chip">Human-approved · no auto-merge</span>
      </header>
      <PlatformStatus />
    </main>
  );
}
