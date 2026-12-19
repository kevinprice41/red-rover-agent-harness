import { useEffect, useState } from "react";
import { api, type Capability, type Run, type Status } from "./api";

type Route = { name: "runs" } | { name: "registry" } | { name: "design"; page: string };

export function App() {
  const [route, setRoute] = useState<Route>(parseRoute());
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onHash = () => setRoute(parseRoute());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api.status().then(setStatus).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : String(reason)));
  }, []);

  return (
    <div className="shell">
      <header className="nav">
        <a className="brand" href="#/runs">
          <b>Red Rover</b>
          <small>Harness validator</small>
        </a>
        <nav className="nav-links">
          <a href="#/runs" aria-current={route.name === "runs" ? "page" : undefined}>Runs</a>
          <a href="#/registry" aria-current={route.name === "registry" ? "page" : undefined}>Registry</a>
          <a href="#/design/README.md" aria-current={route.name === "design" ? "page" : undefined}>Design</a>
        </nav>
      </header>
      <div className="status-bar">
        <span>Service · /v1</span>
        <span>Store · {status?.store || "…"}</span>
        <span>Gateway · {status?.gateway ? "live" : "fixtures"}</span>
        <span>LiteLLM · {status?.litellm ? "configured" : "local selection"}</span>
        <span>{status?.environmentId}</span>
      </div>
      <main className="page">
        {error ? <p className="banner">{error}</p> : null}
        {route.name === "runs" ? <RunsPage status={status} onError={setError} /> : null}
        {route.name === "registry" ? <RegistryPage onError={setError} /> : null}
        {route.name === "design" ? <DesignPage page={route.page} onError={setError} /> : null}
      </main>
    </div>
  );
}

function RunsPage({ status, onError }: { status: Status | null; onError: (value: string | null) => void }) {
  const [productId, setProductId] = useState("intake-recovery");
  const [workflow, setWorkflow] = useState("intake.recovery-review@1");
  const [goal, setGoal] = useState("Say where usr_17 left off on intake-recovery");
  const [runs, setRuns] = useState<Run[]>([]);
  const [current, setCurrent] = useState<Run | null>(null);

  useEffect(() => {
    api.runs().then((body) => setRuns(body.runs)).catch((reason: unknown) => onError(String(reason)));
  }, [onError, current]);

  useEffect(() => {
    if (productId === "store-pickup") {
      setWorkflow("storefront.offer-review@1");
      setGoal("Review offer OFF-01");
    } else {
      setWorkflow("intake.recovery-review@1");
      setGoal("Say where usr_17 left off on intake-recovery");
    }
  }, [productId]);

  return (
    <>
      <p className="kicker">Control plane</p>
      <h1>Start a run</h1>
      <p className="lede">The validator calls the same `/v1` routes a workbench or BFF uses. A completed assistant turn returns a selection, not props.</p>
      <section className="card">
        <label>Product
          <select value={productId} onChange={(event) => setProductId(event.target.value)}>
            {(status?.products || ["intake-recovery", "store-pickup"]).map((id) => <option key={id}>{id}</option>)}
          </select>
        </label>
        <label>Workflow
          <select value={workflow} onChange={(event) => setWorkflow(event.target.value)}>
            {(status?.workflows || [workflow]).map((id) => <option key={id}>{id}</option>)}
          </select>
        </label>
        <label>Goal
          <textarea value={goal} onChange={(event) => setGoal(event.target.value)} rows={3} />
        </label>
        <button
          className="primary"
          onClick={() => {
            onError(null);
            api.start({
              productId,
              workflow,
              goal,
              generation: productId === "intake-recovery" ? 42 : 7,
              input: productId === "intake-recovery" ? { draftId: "drf_01" } : { sku: "SKU-01" },
            }).then(setCurrent).catch((reason: unknown) => onError(String(reason)));
          }}
        >
          POST /v1/runs
        </button>
      </section>
      {current ? (
        <section className="card">
          <h2>{current.run_id} · {current.status}</h2>
          <p>Session {current.session_id} · generation {current.generation}</p>
          {current.output?.selection ? <pre>{JSON.stringify(current.output.selection, null, 2)}</pre> : null}
          {current.plan?.citations?.length ? <p>Citations: {current.plan.citations.join(", ")}</p> : null}
          <table>
            <thead><tr><th>Step</th><th>Status</th></tr></thead>
            <tbody>
              {(current.checkpoints || []).map((item) => (
                <tr key={item.step_id}><td>{item.step_id}</td><td>{item.status}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : null}
      <section className="card">
        <h2>Recent runs</h2>
        <table>
          <thead><tr><th>Run</th><th>Product</th><th>Status</th></tr></thead>
          <tbody>
            {runs.map((run) => (
              <tr key={run.run_id}>
                <td><button onClick={() => api.run(run.run_id).then(setCurrent).catch((reason: unknown) => onError(String(reason)))}>{run.run_id}</button></td>
                <td>{run.product_id}</td>
                <td>{run.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}

function RegistryPage({ onError }: { onError: (value: string | null) => void }) {
  const [items, setItems] = useState<Capability[]>([]);
  useEffect(() => {
    api.registry().then((body) => setItems(body.capabilities)).catch((reason: unknown) => onError(String(reason)));
  }, [onError]);
  return (
    <>
      <p className="kicker">Capability registry</p>
      <h1>Published working set</h1>
      <p className="lede">A run pins versions from this set. Search is for planning. Dispatch uses resolve by name.</p>
      <table>
        <thead><tr><th>Kind</th><th>Id</th><th>Version</th><th>Scope</th></tr></thead>
        <tbody>
          {items.map((item) => (
            <tr key={`${item.id}@${item.version}`}>
              <td>{item.kind}</td>
              <td>{item.id}</td>
              <td>{item.version}</td>
              <td>{item.productScope || "platform"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function DesignPage({ page, onError }: { page: string; onError: (value: string | null) => void }) {
  const [pages, setPages] = useState<string[]>([]);
  const [source, setSource] = useState("");
  useEffect(() => {
    api.docs().then((body) => setPages(body.pages)).catch((reason: unknown) => onError(String(reason)));
  }, [onError]);
  useEffect(() => {
    api.doc(page).then(setSource).catch((reason: unknown) => onError(String(reason)));
  }, [page, onError]);
  return (
    <>
      <p className="kicker">Design</p>
      <h1>{page}</h1>
      <p>
        {pages.map((item) => (
          <a key={item} href={`#/design/${item}`} style={{ marginRight: 12 }}>{item}</a>
        ))}
      </p>
      <article className="docs" dangerouslySetInnerHTML={{ __html: renderMarkdown(source, page) }} />
    </>
  );
}

function parseRoute(): Route {
  const hash = window.location.hash.replace(/^#\/?/, "");
  const [name, ...rest] = hash.split("/");
  if (name === "design") return { name: "design", page: rest.join("/") || "README.md" };
  if (name === "registry") return { name: "registry" };
  return { name: "runs" };
}

function resolveDocPath(page: string, href: string) {
  if (href.startsWith("http") || href.startsWith("#") || href.startsWith("/")) return href;
  const base = page.includes("/") ? page.slice(0, page.lastIndexOf("/") + 1) : "";
  const parts = `${base}${href}`.split("/");
  const resolved: string[] = [];
  for (const part of parts) {
    if (!part || part === ".") continue;
    if (part === "..") resolved.pop();
    else resolved.push(part);
  }
  return resolved.join("/");
}

function renderMarkdown(source: string, page: string) {
  const escaped = source.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const withImages = escaped.replace(/!\[([^\]]*)\]\(([^)]+)\)/g, (_match, alt, href) => {
    const resolved = resolveDocPath(page, href);
    const src = resolved.startsWith("http") ? resolved : `/api/docs/${resolved}`;
    return `<img alt="${alt}" src="${src}" />`;
  });
  return withImages
    .replace(/```[\s\S]*?```/g, (block) => `<pre>${block.replace(/```\w*\n?/, "").replace(/```$/, "")}</pre>`)
    .replace(/^### (.*)$/gm, "<h3>$1</h3>")
    .replace(/^## (.*)$/gm, "<h2>$1</h2>")
    .replace(/^# (.*)$/gm, "<h1>$1</h1>")
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_match, label, href) => {
      const resolved = resolveDocPath(page, href);
      const target = resolved.endsWith(".md") ? `#/design/${resolved}` : href.startsWith("http") ? href : resolved;
      return `<a href="${target}">${label}</a>`;
    })
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/^\s*[-*] (.*)$/gm, "<li>$1</li>")
    .replace(/^\|(.+)\|$/gm, (row) => {
      if (/^\|?\s*-+/.test(row.replace(/\|/g, ""))) return "";
      const cells = row.split("|").slice(1, -1).map((cell) => `<td>${cell.trim()}</td>`).join("");
      return `<tr>${cells}</tr>`;
    })
    .replace(/(<tr>.*<\/tr>\n?)+/g, (table) => `<table>${table}</table>`)
    .replace(/\n\n/g, "</p><p>")
    .replace(/^/, "<p>")
    .concat("</p>");
}
