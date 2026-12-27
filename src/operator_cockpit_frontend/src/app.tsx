import { type ReactNode, useEffect, useState, useSyncExternalStore } from "react";
import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { Navigate, Route, Routes, useLocation } from "react-router";
import { familyKey, type OwnerGate, ownerEvent, ownerGate, type QueryFamily, watchOwner } from "./api";
import { CommandPosture, CommandSessionProvider } from "./commands";
import { STREAM_NOTICE, StreamRefreshController } from "./stream";
import { Button, NavItem, oldestRead } from "./ui";
import { HermesWorkspace, OwnerLine, SignIn } from "./views/chat";
import { MarketView } from "./views/markets";
import { AuditView, OpsView } from "./views/ops";
import { OverviewView } from "./views/overview";
import { PaperView } from "./views/paper";
import { AlphaView, ExperimentsView, StrategiesView } from "./views/research";

// ---------------------------------------------------------------------------
// Shell and routes
// ---------------------------------------------------------------------------

type ViewDefinition = { path: string; label: string; family: QueryFamily; element: ReactNode };

export const VIEWS: readonly ViewDefinition[] = [
  { path: "/overview", label: "Overview", family: "overview", element: <OverviewView /> },
  { path: "/markets", label: "Market Truth", family: "market", element: <MarketView /> },
  { path: "/experiments", label: "Experiments", family: "experiments", element: <ExperimentsView /> },
  { path: "/strategies", label: "Strategies", family: "strategies", element: <StrategiesView /> },
  { path: "/hermes", label: "Hermes", family: "hermes", element: <HermesWorkspace /> },
  { path: "/alpha", label: "Alpha Research", family: "alpha", element: <AlphaView /> },
  { path: "/ops", label: "Operations", family: "ops", element: <OpsView /> },
  { path: "/paper", label: "Paper Operations", family: "paper", element: <PaperView /> },
  { path: "/audit", label: "Audit / Health", family: "audit", element: <AuditView /> },
];

// S10-CAP-FINAL-CONTROL-CENTER-01: five groups over the same nine routes.
const at = (...paths: string[]) => paths.map((path) => VIEWS.find((view) => view.path === path)!);
const NAV_GROUPS: readonly [string, readonly ViewDefinition[]][] = [
  ["Overview", at("/overview")],
  ["Trading", at("/paper", "/strategies")],
  ["Markets", at("/markets")],
  ["Intelligence", at("/hermes", "/alpha", "/experiments")],
  ["Operations", at("/ops", "/audit")],
];

const VIEW_SUMMARIES: Record<string, string> = {
  "/overview": "The simulated paper account, its risk and gaps, and the latest records.",
  "/markets": "Recent normalized market observations, as recorded.",
  "/experiments": "Preregistered experiments, lifecycle and evidence receipts.",
  "/strategies": "StrategyLifecycle state, lineage and governance posture.",
  "/hermes": "Ask Hermes, read its recorded judgments and see the recorded roles. Hermes gives soft research judgments and has no authority.",
  "/alpha": "Recorded Alpha Factory research memory and the latest recorded discovery queue.",
  "/ops": "Portfolio policy, budget reservations, recorded gateway state and recorded operations.",
  "/paper": "The simulated paper account over time, its orders, fills, positions and risk.",
  "/audit": "Source health and recent audit records.",
};

function RefreshControl({ family }: { family: QueryFamily }) {
  const queryClient = useQueryClient();
  const fetching = useIsFetching({ queryKey: familyKey(family) }) > 0;
  // Invalidate only the active route family; inactive pages keep their cached evidence.
  const refresh = () => void queryClient.invalidateQueries({ queryKey: familyKey(family) });
  return (
    <Button variant="primary" onClick={refresh} busy={fetching} disabled={fetching}>
      {fetching ? "Refreshing…" : "Refresh"}
    </Button>
  );
}

/** Since when everything on this page is at least read: the oldest answer that it shows now. It is not the age of the data. */
function ReadTime({ family }: { family: QueryFamily }) {
  const cache = useQueryClient().getQueryCache();
  const last = useSyncExternalStore(
    (changed) => cache.subscribe(changed),
    () => oldestRead(cache.findAll({ queryKey: familyKey(family), type: "active" }).map((query) => query.state.dataUpdatedAt)),
  );
  return <span>{last === null ? "Nothing read yet" : `Page read ${new Date(last).toISOString().slice(11, 19)} UTC`}</span>;
}

const GATE_WORDS: Record<Exclude<OwnerGate, "OPEN">, [string, string]> = {
  SIGN_IN: ["Sign in", "This address shows the Control Center to its owner only."],
  ENDED: ["Session ended", "You signed out, or the session ended or was withdrawn. Sign in to go on at the same page."],
  REFUSED: [
    "Address refused",
    "The server does not answer under this address or by this way. Use the private address of the runbook, or an SSH tunnel to the loopback port of the server.",
  ],
};

/** Takes the place of all pages. When it shows, the pages are gone, and it drops what they had read from memory. */
function ClosedPage({ gate }: { gate: Exclude<OwnerGate, "OPEN"> }) {
  const queryClient = useQueryClient();
  const [name, words] = GATE_WORDS[gate];
  useEffect(() => {
    document.title = `${name} | Control Center`;
    queryClient.clear();
  }, [name, queryClient]);
  return (
    <main className="closed-page" id="content">
      <p className="brand-name">Obsidian Research, Control Center</p>
      <h1>{name}</h1>
      <p role="status">{words}</p>
      {gate === "REFUSED" ? <Button onClick={() => ownerEvent("TRY_AGAIN")}>Try again</Button> : <SignIn onDone={() => ownerEvent("TRY_AGAIN")} />}
    </main>
  );
}

export function ControlCenter() {
  const gate = useSyncExternalStore(watchOwner, ownerGate);
  return gate === "OPEN" ? <Workspaces /> : <ClosedPage gate={gate} />;
}

function Workspaces() {
  const { pathname } = useLocation();
  const [menu, setMenu] = useState(false);
  const active = VIEWS.find((view) => view.path === pathname) ?? VIEWS[0];
  useEffect(() => {
    document.title = `${active.label} | Control Center`;
  }, [active.label]);
  return (
    <CommandSessionProvider>
      <a className="skip-link" href="#content">
        Skip to the content
      </a>
      <div className="shell">
        <aside className="sidebar">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true" />
            <span className="brand-text">
              <span className="brand-name">Obsidian Research</span>
              <span className="brand-sub">Control Center</span>
            </span>
            <button type="button" className="menu-button" aria-expanded={menu} aria-controls="navigation" onClick={() => setMenu(!menu)}>
              {menu ? "Close menu" : "Menu"}
            </button>
          </div>
          <div id="navigation" className={menu ? "drawer drawer-open" : "drawer"}>
            <nav aria-label="Control Center views" onClick={() => setMenu(false)}>
              {NAV_GROUPS.map(([name, views]) => (
                <div key={name} className="nav-group" role="group" aria-label={name}>
                  {(views.length > 1 || views[0].label !== name) && <span className="nav-group-label">{name}</span>}
                  {views.map((view) => (
                    <NavItem key={view.path} to={view.path}>
                      {view.label}
                    </NavItem>
                  ))}
                </div>
              ))}
            </nav>
            <div className="posture" role="group" aria-label="Authority posture">
              <CommandPosture />
              <span>Hermes: soft judgments only</span>
              <span>Alpha: research records only</span>
              <span>Ops: reservations + recorded state only</span>
              <span>No execution or live authority</span>
            </div>
          </div>
        </aside>
        <main className="main" id="content" tabIndex={-1}>
          <div className="context-bar" role="group" aria-label="Mode and refresh">
            <span className="mode mode-paper">SIMULATED PAPER</span>
            <span className="mode">LIVE READ ONLY</span>
            <StreamRefreshController family={active.family} />
            <ReadTime family={active.family} />
            <OwnerLine />
          </div>
          <header className="page-header">
            <div className="page-heading">
              <h1>{active.label}</h1>
              <p className="page-summary">{VIEW_SUMMARIES[active.path]}</p>
            </div>
            <div className="page-actions">
              <RefreshControl family={active.family} />
            </div>
          </header>
          <Routes>
            <Route path="/" element={<Navigate to="/overview" replace />} />
            {VIEWS.map((view) => (
              <Route key={view.path} path={view.path} element={view.element} />
            ))}
            <Route path="*" element={<Navigate to="/overview" replace />} />
          </Routes>
          <p className="stream-notice">{STREAM_NOTICE}</p>
        </main>
      </div>
    </CommandSessionProvider>
  );
}
