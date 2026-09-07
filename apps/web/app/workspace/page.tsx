import { GitHubWorkspace } from "../../components/github-workspace";
import { InfrastructureWorkspace } from "../../components/infrastructure-workspace";

export default function WorkspacePage() {
  return (
    <main className="workspace-page">
      <header className="workspace-header">
        <div>
          <p className="eyebrow">Authenticated engineering workflow</p>
          <h1>Build from evidence. Publish by approval.</h1>
          <p className="lede">Choose an authorized issue, capture its immutable base, and follow real analysis, planning, sandbox execution, verification, review, and pull-request state.</p>
        </div>
        <span className="phase-chip">Canonical state · durable recovery</span>
      </header>
      <GitHubWorkspace />
      <details className="diagnostic-disclosure">
        <summary>Local/test infrastructure diagnostic</summary>
        <p>This secondary diagnostic remains available for the frozen Phase 2 infrastructure path.</p>
        <InfrastructureWorkspace />
      </details>
    </main>
  );
}
