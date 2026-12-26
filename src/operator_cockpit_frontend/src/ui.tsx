import { type ReactNode } from "react";
import { type UseQueryResult } from "@tanstack/react-query";
import { Link, NavLink, useSearchParams } from "react-router";
import { type JsonValue, type ListResponse, SafeApiError, toSafeErrorCode } from "./api";

// ---------------------------------------------------------------------------
// Source-owned primitives
// ---------------------------------------------------------------------------

export type Tone = "neutral" | "success" | "warning" | "danger";

export function Button({
  children,
  onClick,
  variant = "secondary",
  busy = false,
  disabled = false,
}: {
  children: ReactNode;
  onClick: () => void;
  variant?: "primary" | "secondary" | "link";
  busy?: boolean;
  disabled?: boolean;
}) {
  return (
    <button type="button" className={`btn btn-${variant}`} onClick={onClick} disabled={disabled} aria-busy={busy || undefined}>
      {children}
    </button>
  );
}

export function NavItem({ to, children }: { to: string; children: ReactNode }) {
  return (
    <NavLink to={to} className={({ isActive }) => (isActive ? "nav-item active" : "nav-item")}>
      {children}
    </NavLink>
  );
}

export function StatusPill({ children, tone = "neutral" }: { children: ReactNode; tone?: Tone }) {
  return <span className={`pill pill-${tone}`}>{children}</span>;
}

export function Panel({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className="panel">
      {title && <h2 className="panel-title">{title}</h2>}
      {children}
    </section>
  );
}

export function Metric({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="metric">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

export function MetricGrid({ children }: { children: ReactNode }) {
  return <dl className="metric-grid">{children}</dl>;
}

export function DataTable({ label, headers, children }: { label: string; headers: string[]; children: ReactNode }) {
  return (
    <div className="table-wrap" role="region" aria-label={label} tabIndex={0}>
      <table>
        <thead>
          <tr>
            {headers.map((header) => (
              <th key={header} scope="col">
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Token({ children }: { children: ReactNode }) {
  return <span className="token">{children}</span>;
}

export function StateSurface({ kind, children }: { kind: "loading" | "empty" | "error"; children: ReactNode }) {
  return (
    <div className={`state state-${kind}`} role={kind === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}

export function SafeError({ error, label = "this source" }: { error: unknown; label?: string }) {
  if (error instanceof SafeApiError && error.needs !== null) return <NotConfigured what={`“${label}”`} flag={error.needs} />;
  return (
    <StateSurface kind="error">
      Source unavailable. Safe code: <code>{toSafeErrorCode(error)}</code>
    </StateSurface>
  );
}

/** Renders first-load, safe-error, empty and ready states for one query. */
export function QueryState<T>({
  query,
  label,
  isEmpty,
  children,
}: {
  query: UseQueryResult<T>;
  label: string;
  isEmpty?: (data: T) => boolean;
  children: (data: T) => ReactNode;
}) {
  if (query.data === undefined) {
    if (query.isError) return <SafeError error={query.error} label={label} />;
    return <StateSurface kind="loading">Loading {label}…</StateSurface>;
  }
  return (
    <>
      {query.isError && (
        <p className="inline-alert" role="alert">
          Refresh failed; showing the last loaded {label}. Safe code: <code>{toSafeErrorCode(query.error)}</code>
        </p>
      )}
      {isEmpty?.(query.data) ? (
        <StateSurface kind="empty">No {label} in this view.</StateSurface>
      ) : (
        children(query.data)
      )}
    </>
  );
}

export const isEmptyList = <T,>(data: ListResponse<T>) => data.count === 0;
export const yesNo = (value: boolean) => (value ? "Yes" : "No");

export function Notice({ children }: { children: ReactNode }) {
  return (
    <aside className="notice" role="note">
      {children}
    </aside>
  );
}

export function DetailList({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="detail-grid">
      {items.map(([key, value]) => (
        <div key={key}>
          <dt>{key}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function JsonBlock({ value }: { value: JsonValue }) {
  return <pre className="json-block">{JSON.stringify(value, null, 2)}</pre>;
}

export function TextList({ title, items }: { title: string; items: string[] }) {
  return (
    <section className="evidence-section">
      <h3>{title}</h3>
      {items.length === 0 ? (
        <p className="muted">None recorded.</p>
      ) : (
        <ul>
          {items.map((item, index) => (
            <li key={index}>{item}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function RefList({ title, refs }: { title: string; refs: string[] }) {
  return (
    <section className="evidence-section">
      <h3>{title}</h3>
      {refs.length === 0 ? (
        <p className="muted">None recorded.</p>
      ) : (
        <ul className="ref-list">
          {refs.map((ref) => (
            <li key={ref}>
              <Token>{ref}</Token>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function ReasonCodes({ codes }: { codes: string[] }) {
  if (codes.length === 0) return <span className="muted">None</span>;
  return (
    <span className="tag-row">
      {codes.map((code) => (
        <Token key={code}>{code}</Token>
      ))}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Pure display functions (S10-CAP-FINAL-CONTROL-CENTER-01). No component and no clock: the tests run them as they stand.
// A value that is not known never becomes a number, and the text of the source always stays reachable.
// ---------------------------------------------------------------------------

export type Shown = { text: string; full: string | null; reason: string | null; sign: "minus" | "plus" | "zero" | null };

const DECIMAL = /^([+-]?)(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d{1,3}))?$/;
export const unknownValue = (reason: string): Shown => ({ text: "—", full: null, reason, sign: null });

/** The sign and the digits of one decimal text, or null for everything that is not a plain number. */
export function decimalParts(value: unknown): { minus: boolean; whole: string; fraction: string } | null {
  const match = typeof value === "string" || typeof value === "number" ? DECIMAL.exec(String(value)) : null;
  if (match === null) return null;
  const shift = Number(match[4] ?? 0);
  let whole = match[2];
  let fraction = match[3] ?? "";
  if (shift > 0) {
    fraction = fraction.padEnd(shift, "0");
    whole += fraction.slice(0, shift);
    fraction = fraction.slice(shift);
  } else if (shift < 0) {
    whole = whole.padStart(1 - shift, "0");
    fraction = whole.slice(shift) + fraction;
    whole = whole.slice(0, shift);
  }
  whole = whole.replace(/^0+(?=\d)/, "");
  const zero = /^0*$/.test(whole + fraction);
  return { minus: match[1] === "-" && !zero, whole, fraction: fraction.replace(/0+$/, "") };
}

/** A decimal of the source for the screen: grouped, at most `places` decimals, and never zero when it is not zero. */
export function decimal(value: unknown, reason: string, { places = 4, plus = false }: { places?: number; plus?: boolean } = {}): Shown {
  const parts = decimalParts(value);
  if (parts === null) return unknownValue(reason);
  let digits = parts.whole + parts.fraction.slice(0, places).padEnd(places, "0");
  if ((parts.fraction[places] ?? "0") >= "5") digits = (BigInt(digits) + 1n).toString().padStart(places + 1, "0");
  const whole = digits.slice(0, digits.length - places).replace(/\B(?=(\d{3})+$)/g, ",");
  const fraction = places === 0 ? "" : digits.slice(-places).replace(/0+$/, "");
  const zero = parts.whole === "0" && parts.fraction === "";
  const sign = zero ? "zero" : parts.minus ? "minus" : "plus";
  const mark = parts.minus ? "−" : plus && !zero ? "+" : "";
  const tiny = !zero && /^[0,]*$/.test(whole + fraction);
  const text = tiny ? `${mark}<${places === 0 ? "1" : `0.${"0".repeat(places - 1)}1`}` : mark + whole + (fraction === "" ? "" : `.${fraction}`);
  return { text, full: String(value), reason: null, sign };
}

/** A share of a named whole in percent; without a whole there is no percentage. */
export function percent(part: unknown, whole: unknown, reason: string): Shown {
  const [a, b] = [decimalParts(part), decimalParts(whole)];
  const [x, y] = [Number(part), Number(whole)];
  if (a === null || b === null || !Number.isFinite(x) || !Number.isFinite(y) || y <= 0) return unknownValue(reason);
  const shown = decimal(((100 * x) / y).toFixed(20), reason, { places: 2 });
  return { ...shown, text: `${shown.text} %`, full: `${part} of ${whole}` };
}

/** A code or an id of the source. Empty text and the word UNKNOWN are not known. */
export function word(value: unknown, reason: string): Shown {
  const text = typeof value === "string" ? value.trim() : typeof value === "number" && Number.isFinite(value) ? String(value) : "";
  return text === "" || text === "UNKNOWN" ? unknownValue(reason) : { text, full: null, reason: null, sign: null };
}

/** Nanoseconds since 1970, or an ISO time in UTC, as UTC to the second. */
export function utc(ns: unknown): string | null {
  const iso = typeof ns === "string" ? /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})(?:\.\d+)?Z$/.exec(ns) : null;
  if (iso !== null) return `${iso[1]} ${iso[2]} UTC`;
  const text = typeof ns === "number" && Number.isInteger(ns) && ns > 0 ? BigInt(ns).toString() : typeof ns === "string" ? ns : "";
  if (!/^[1-9]\d{9,18}$/.test(text)) return null;
  return `${new Date(Number(BigInt(text) / 1_000_000n)).toISOString().slice(0, 19).replace("T", " ")} UTC`;
}

/** How long one recorded time lies before another one, in the largest whole unit; null when one of them is not known. */
export function age(from: unknown, to: unknown): string | null {
  if (typeof from !== "number" || typeof to !== "number" || !(from > 0) || !(to >= from)) return null;
  const seconds = Math.floor((to - from) / 1e9);
  const [size, name] = seconds >= 172_800 ? [86_400, "days"] : seconds >= 7200 ? [3600, "hours"] : seconds >= 120 ? [60, "minutes"] : [1, "seconds"];
  return `${Math.floor(seconds / size)} ${name}`;
}

/** The exact sum of the source's decimals; null when one of them is not known. */
export function total(values: readonly unknown[]): string | null {
  const parts = values.map(decimalParts);
  const places = parts.reduce((most, part) => Math.max(most, part?.fraction.length ?? 0), 0);
  let sum = 0n;
  for (const part of parts) {
    if (part === null) return null;
    const digits = BigInt(part.whole + part.fraction.padEnd(places, "0"));
    sum += part.minus ? -digits : digits;
  }
  const text = (sum < 0n ? -sum : sum).toString().padStart(places + 1, "0");
  const point = text.length - places;
  return `${sum < 0n ? "-" : ""}${text.slice(0, point)}${places === 0 ? "" : `.${text.slice(point)}`}`;
}

export type PlotPoint = { sequence: number; time_ns: number; value: string | null };

/** Runs of neighbouring points that have a value. Nothing is joined across a point without one. */
export function segments(points: readonly PlotPoint[]): PlotPoint[][] {
  const runs: PlotPoint[][] = [];
  let open: PlotPoint[] | null = null;
  for (const point of points) {
    if (decimalParts(point.value) === null) open = null;
    else if (open === null) runs.push((open = [point]));
    else open.push(point);
  }
  return runs;
}

/** How far each known value lies under the highest known value before it; a point without a value stays without one. */
export function falls(points: readonly PlotPoint[]): PlotPoint[] {
  let top: number | null = null;
  return points.map((point) => {
    if (decimalParts(point.value) === null) return { ...point, value: null };
    const value = Number(point.value);
    top = top === null ? value : Math.max(top, value);
    return { ...point, value: String(Number((value - top).toFixed(8))) };
  });
}

/** The lowest and the highest value of a plot with some room, and three to five round marks between them. */
export function scale(points: readonly PlotPoint[]): { low: number; high: number; marks: number[] } | null {
  const values = points.filter((point) => decimalParts(point.value) !== null).map((point) => Number(point.value));
  if (values.length === 0) return null;
  let [low, high] = [values[0], values[0]];
  for (const value of values) {
    if (value < low) low = value;
    if (value > high) high = value;
  }
  const room = high > low ? (high - low) * 0.08 : Math.max(Math.abs(high) * 0.01, 1);
  low -= room;
  high += room;
  const raw = (high - low) / 4;
  const unit = 10 ** Math.floor(Math.log10(raw));
  const step = unit * ([1, 2, 2.5, 5, 10].find((size) => size * unit >= raw) ?? 10);
  const marks: number[] = [];
  for (let mark = Math.ceil(low / step); mark * step <= high; mark += 1) marks.push(Number((mark * step).toPrecision(12)));
  return { low, high, marks };
}

/** A plot in words: its range in time, its first, last, lowest and highest known value and how many points have none. */
export function describe(points: readonly PlotPoint[], unit: string, kind = "points"): string {
  if (points.length === 0) return "No point is recorded.";
  const known = points.filter((point) => decimalParts(point.value) !== null);
  const say = (point: PlotPoint) => `${decimal(point.value, "").text} ${unit}`;
  const missing = points.length - known.length;
  const gap = missing === 0 ? "" : ` ${missing} of ${points.length} ${kind} have no value; the line is broken there.`;
  const range = `${utc(points[0].time_ns) ?? "unknown time"} to ${utc(points[points.length - 1].time_ns) ?? "unknown time"}.`;
  if (known.length === 0) return `${range} No point has a value.`;
  const order = [...known].sort((a, b) => Number(a.value) - Number(b.value));
  return `${range} First ${say(known[0])}, last known ${say(known[known.length - 1])}, lowest ${say(order[0])}, highest ${say(order[order.length - 1])}.${gap}`;
}

/** The time of the oldest answer; null when nothing was read. A page is only as new as its oldest part. */
export function oldestRead(times: readonly number[]): number | null {
  const read = times.filter((time) => time > 0);
  return read.length === 0 ? null : Math.min(...read);
}

/** The first name of the list for everything that is not in it. */
export const oneOf = <T extends string>(names: readonly T[], value: unknown): T => names.find((name) => name === value) ?? names[0];

// End of the pure display functions.

/** One value with its sign and unit, or a dash with the reason next to it. The full text of the source is the title. */
/** Red is only for a result below zero; `plain` is for costs, where a negative number is not a loss. */
export function Value({ shown, unit, plain }: { shown: Shown; unit?: string; plain?: boolean }) {
  if (shown.reason !== null) {
    return (
      <span className="value value-none">
        <span aria-hidden="true">—</span> <span className="reason">{shown.reason}</span>
      </span>
    );
  }
  return (
    <span className={`value${shown.sign === "minus" && !plain ? " value-minus" : ""}`} title={shown.full ?? undefined}>
      {shown.text}
      {unit !== undefined && <span className="unit"> {unit}</span>}
    </span>
  );
}

/** A key figure: its name, its value and one line of context. */
export function KeyFigure({ label, shown, unit, children }: { label: string; shown: Shown; unit?: string; children?: ReactNode }) {
  return (
    <div className="figure">
      <dt>{label}</dt>
      <dd>
        <Value shown={shown} unit={unit} />
        {children !== undefined && <span className="figure-note">{children}</span>}
      </dd>
    </div>
  );
}

/** A recorded time in nanoseconds as UTC; the exact number of the source is the title. */
export function Moment({ ns, none = "not recorded" }: { ns: number | string | null; none?: string }) {
  if (ns === null) return <>{none}</>;
  return <span title={`${ns} ns`}>{utc(ns) ?? `${ns} ns`}</span>;
}

/** Where a section comes from and what its last record is. */
export function Source({ name, last }: { name: string; last: string | null }) {
  return (
    <p className="source-line">
      Source: {name}. {last === null ? "The source records no time." : `Last record: ${last}.`}
    </p>
  );
}

/** A source that nobody configured is a state with its flag, not an error. */
export function NotConfigured({ what, flag }: { what: string; flag: string }) {
  return (
    <StateSurface kind="empty">
      <span>
        {what} is not configured for this Control Center. The start option <code>{flag}</code> supplies it.
      </span>
    </StateSurface>
  );
}

export const notConfigured = (query: UseQueryResult<unknown>) =>
  query.data === undefined && query.error !== null && toSafeErrorCode(query.error) === "NOT_FOUND";

/** Tabs that are part of the address: ?tab=NAME. An unknown name shows the first one. */
export function useTab<T extends string>(names: readonly T[]): T {
  const [query] = useSearchParams();
  return oneOf(names, query.get("tab"));
}

export function Tabs<T extends string>({ label, tabs, active }: { label: string; tabs: readonly (readonly [T, string])[]; active: T }) {
  return (
    <nav className="tabs" aria-label={label}>
      {tabs.map(([name, text]) => (
        <Link key={name} className="tab" to={`?tab=${name}`} aria-current={name === active ? "page" : undefined}>
          {text}
        </Link>
      ))}
    </nav>
  );
}

// The link carries only the name of a view and an id; opening it sends nothing.
export type AskView = "overview" | "paper" | "strategy" | "assessment" | "role" | "market" | "experiment" | "operations";

export function AskHermes({ view, id, children = "Ask Hermes about this" }: { view: AskView; id?: string; children?: ReactNode }) {
  const context = `view=${view}${id === undefined ? "" : `&id=${encodeURIComponent(id)}`}`;
  return (
    <Link className="ask-link" to={`/hermes?tab=conversation&${context}`}>
      {children}
    </Link>
  );
}
