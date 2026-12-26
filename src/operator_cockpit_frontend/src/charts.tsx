import { type PointerEvent, type ReactNode, useId, useMemo, useState } from "react";
import { type DiscoveryLaneName, type Overview } from "./api";
import { DataTable, decimal, decimalParts, describe, type PlotPoint, scale, segments, utc, Value } from "./ui";

// ---------------------------------------------------------------------------
// S10-CC-UX-01 chart primitives. Read only: each draws counts already present in one existing
// DTO. No count is summed into another, no time axis is implied and every bar carries its
// number as text. Selecting a series discloses what it measures, and the same numbers are
// always available as a plain table.
// ---------------------------------------------------------------------------

type ChartTone = "reference" | "accepted" | "quarantined" | "gap" | "core" | "exploration" | "audit" | "held";
type ChartSeries = { key: string; label: string; value: number; tone: ChartTone; relation: string; detail: string };

export const share = (value: number, scale: number) => (scale > 0 ? Math.min(100, (value / scale) * 100) : 0);

function SeriesButton({
  series,
  width,
  selected,
  onSelect,
}: {
  series: ChartSeries;
  width: number | null;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button type="button" className={`series series-${series.tone}`} aria-pressed={selected} onClick={onSelect}>
      <span className="series-head">
        <span className="series-label">{series.label}</span>
        <span className="series-value">{series.value.toLocaleString("en-US")}</span>
      </span>
      {width !== null && (
        <span className="series-track" aria-hidden="true">
          <span className="series-fill" style={{ width: `${width}%` }} />
        </span>
      )}
      <span className="series-relation">{series.relation}</span>
    </button>
  );
}

function ChartTable({ label, series }: { label: string; series: ChartSeries[] }) {
  return (
    <DataTable label={label} headers={["Series", "Count", "What it measures"]}>
      {series.map((item) => (
        <tr key={item.key}>
          <td>{item.label}</td>
          <td className="num">{item.value.toLocaleString("en-US")}</td>
          <td>{item.detail}</td>
        </tr>
      ))}
    </DataTable>
  );
}

function ChartFrame({
  title,
  caption,
  series,
  selected,
  children,
}: {
  title: string;
  caption: ReactNode;
  series: ChartSeries[];
  selected: ChartSeries | undefined;
  children: ReactNode;
}) {
  const [asTable, setAsTable] = useState(false);
  return (
    <figure className="chart" aria-label={title}>
      <figcaption className="chart-head">
        <span className="chart-title">{title}</span>
        <button type="button" className="chart-toggle" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>
          {asTable ? "Show chart" : "Show table"}
        </button>
      </figcaption>
      <p className="chart-caption">{caption}</p>
      {asTable ? <ChartTable label={title} series={series} /> : children}
      <p className="chart-detail" aria-live="polite">
        {selected ? (
          <>
            <strong>{selected.label}.</strong> {selected.detail}
          </>
        ) : (
          "Select a series to see what it measures."
        )}
      </p>
    </figure>
  );
}

/** Market-truth observation counts against their own normalized reference; gaps stand apart. */
export function ObservationChart({ marketTruth }: { marketTruth: Overview["market_truth"] }) {
  const reference = marketTruth.normalized_count;
  const subsetOf = (value: number) => `${value.toLocaleString("en-US")} of ${reference.toLocaleString("en-US")} normalized`;
  const observations: ChartSeries[] = [
    {
      key: "normalized",
      label: "Normalized observations",
      value: reference,
      tone: "reference",
      relation: "Reference count",
      detail: "Observations normalized by the market-truth source. Accepted and quarantined below are subsets of this count.",
    },
    {
      key: "accepted",
      label: "Accepted",
      value: marketTruth.accepted_count,
      tone: "accepted",
      relation: subsetOf(marketTruth.accepted_count),
      detail: "Normalized observations recorded as accepted. A subset of the reference, not an additional category.",
    },
    {
      key: "quarantined",
      label: "Quarantined",
      value: marketTruth.quarantined_count,
      tone: "quarantined",
      relation: subsetOf(marketTruth.quarantined_count),
      detail: "Normalized observations recorded as quarantined. A subset of the reference, not an additional category.",
    },
  ];
  const gap: ChartSeries = {
    key: "gap",
    label: "Open gap events",
    value: marketTruth.open_gap_count,
    tone: "gap",
    relation: marketTruth.open_gap_count === 0 ? "None recorded as open" : "Separate event count",
    detail: "Gap events are counted separately. They are events, not observations, and are not part of the normalized reference.",
  };
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const all = [...observations, gap];
  return (
    <ChartFrame
      title="Market-truth observations"
      caption="Bars share one scale: the normalized reference. Subsets are not added together."
      series={all}
      selected={all.find((item) => item.key === selectedKey)}
    >
      <div className="series-group" role="group" aria-label="Observation counts">
        {observations.map((item) => (
          <SeriesButton
            key={item.key}
            series={item}
            width={share(item.value, reference)}
            selected={selectedKey === item.key}
            onSelect={() => setSelectedKey(item.key)}
          />
        ))}
      </div>
      <div className="series-group series-group-apart" role="group" aria-label="Gap events (separate count)">
        <SeriesButton series={gap} width={null} selected={selectedKey === gap.key} onSelect={() => setSelectedKey(gap.key)} />
      </div>
    </ChartFrame>
  );
}

const QUEUE_LANES: { lane: DiscoveryLaneName; label: string; tone: ChartTone; selected: boolean; detail: string }[] = [
  { lane: "core", label: "Core priority", tone: "core", selected: true, detail: "Selected into the core research allocation. Not trade priority." },
  { lane: "exploration", label: "Exploration", tone: "exploration", selected: true, detail: "Selected for coverage-seeking research allocation." },
  { lane: "audit", label: "Audit", tone: "audit", selected: true, detail: "Selected as the deterministic audit sample of the remaining research pool." },
  { lane: "deferred", label: "Deferred", tone: "held", selected: false, detail: "Not selected yet: waiting on capture refresh before research." },
  { lane: "skipped_ineligible", label: "Skipped · ineligible", tone: "held", selected: false, detail: "Not selected: market status is outside the recorded policy." },
  { lane: "skipped_capacity", label: "Skipped · capacity", tone: "held", selected: false, detail: "Not selected: eligible, but outside the recorded queue capacity." },
];

/**
 * Discovery lanes from the latest recorded queue. Selected lanes are drawn against the allocation
 * limit; deferred and skipped lanes against the recorded observed-market count, never the capacity.
 */
export function QueueAllocationChart({
  lanes,
  capacity,
  observed,
  focusedLane,
  onFocusLane,
}: {
  lanes: Record<DiscoveryLaneName, unknown[]>;
  capacity: number;
  observed: number;
  focusedLane: DiscoveryLaneName | null;
  onFocusLane: (lane: DiscoveryLaneName) => void;
}) {
  const selectedTotal = QUEUE_LANES.filter((item) => item.selected).reduce((total, item) => total + lanes[item.lane].length, 0);
  // The allocation limit scales only the selected lanes; it is never a denominator for skipped or deferred markets.
  const slotScale = Math.max(capacity, selectedTotal);
  const heldScale = Math.max(observed, 1);
  const series = QUEUE_LANES.map((item): ChartSeries => {
    const value = lanes[item.lane].length;
    return {
      key: item.lane,
      label: item.label,
      value,
      tone: item.tone,
      relation: item.selected ? `Selected · ${value} of ${capacity} allocation slots` : `Not selected · ${value} of ${observed} observed markets`,
      detail: item.detail,
    };
  });
  const chosen = series.slice(0, 3);
  const held = series.slice(3);
  const open = Math.max(0, capacity - selectedTotal);
  return (
    <ChartFrame
      title="Discovery queue allocation"
      caption={
        <>
          {selectedTotal} of {capacity} allocation slots selected{open > 0 ? `, ${open} open` : ""}. Deferred and skipped
          lanes are shown against the {observed} observed markets; capacity is not their denominator.
        </>
      }
      series={series}
      selected={series.find((item) => item.key === focusedLane)}
    >
      <div className="allocation" aria-hidden="true">
        {chosen
          .filter((item) => item.value > 0)
          .map((item) => (
            <span key={item.key} className={`allocation-slot series-${item.tone}`} style={{ width: `${share(item.value, slotScale)}%` }} />
          ))}
        {open > 0 && <span className="allocation-slot allocation-open" style={{ width: `${share(open, slotScale)}%` }} />}
      </div>
      <div className="series-group series-group-columns" role="group" aria-label="Selected lanes">
        {chosen.map((item) => (
          <SeriesButton
            key={item.key}
            series={item}
            width={null}
            selected={focusedLane === item.key}
            onSelect={() => onFocusLane(item.key as DiscoveryLaneName)}
          />
        ))}
      </div>
      <div className="series-group series-group-apart" role="group" aria-label="Lanes not selected">
        {held.map((item) => (
          <SeriesButton
            key={item.key}
            series={item}
            width={share(item.value, heldScale)}
            selected={focusedLane === item.key}
            onSelect={() => onFocusLane(item.key as DiscoveryLaneName)}
          />
        ))}
      </div>
    </ChartFrame>
  );
}

// ---------------------------------------------------------------------------
// S10-CAP-FINAL-CONTROL-CENTER-01 one recorded value over time. The value holds from one record to the next, so the line has
// steps. It is broken where the source has no value: nothing is joined, drawn or filled there but the mark of the gap itself.
// ---------------------------------------------------------------------------

const day = (ns: number) => utc(ns)?.slice(0, 10);
const WIDE = 1000;
const HIGH = 100;

export function TimeChart({
  title,
  unit,
  points,
  reasonAt,
  tone = "value",
  note,
  thinned = false,
}: {
  title: string;
  unit: string;
  points: readonly PlotPoint[];
  reasonAt: (index: number) => string;
  tone?: "value" | "fall";
  note?: ReactNode;
  thinned?: boolean;
}) {
  const [asTable, setAsTable] = useState(false);
  const [chosen, setChosen] = useState<number | null>(null);
  const summaryId = useId();
  const plot = useMemo(() => {
    const range = scale(points);
    if (range === null) return null;
    const start = points[0].time_ns;
    const span = points[points.length - 1].time_ns - start;
    const x = (point: PlotPoint) => (span > 0 ? ((point.time_ns - start) / span) * WIDE : WIDE / 2);
    const y = (value: number) => HIGH - ((value - range.low) / (range.high - range.low)) * HIGH;
    const lines = segments(points).map((run) => {
      const steps = run.map((point, i) => `${i === 0 ? `M${x(point).toFixed(2)} ` : `H${x(point).toFixed(2)}V`}${y(Number(point.value)).toFixed(3)}`);
      // The last known value holds until the next record, which has none; at the very end only a dot is left.
      const next = points[points.indexOf(run[run.length - 1]) + 1];
      return `${steps.join("")}${next === undefined ? "h0.01" : `H${x(next).toFixed(2)}`}`;
    });
    const gaps: { from: number; to: number }[] = [];
    points.forEach((point, i) => {
      if (decimalParts(point.value) !== null) return;
      const to = i + 1 < points.length ? x(points[i + 1]) : WIDE;
      const last = gaps[gaps.length - 1];
      if (last !== undefined && last.to === x(point)) last.to = to;
      else gaps.push({ from: x(point), to });
    });
    return { x, y, lines, gaps, marks: range.marks };
  }, [points]);

  const at = chosen === null ? null : Math.min(chosen, points.length - 1);
  const read = (index: number) => decimal(points[index].value, reasonAt(index));
  const follow = (event: PointerEvent<HTMLDivElement>) => {
    if (plot === null) return;
    const box = event.currentTarget.getBoundingClientRect();
    const target = ((event.clientX - box.left) / box.width) * WIDE;
    // The last record at or before the pointer: that is the value which holds there.
    let [low, high] = [0, points.length - 1];
    while (low < high) {
      const middle = (low + high + 1) >> 1;
      if (plot.x(points[middle]) <= target) low = middle;
      else high = middle - 1;
    }
    setChosen(low);
  };
  const ticks = useMemo(() => {
    if (points.length === 0) return [];
    const [start, end] = [points[0].time_ns, points[points.length - 1].time_ns];
    return end > start ? [0, 1, 2, 3].map((third) => Math.round(start + ((end - start) * third) / 3)) : [start];
  }, [points]);
  const left = at === null || plot === null ? 0 : plot.x(points[at]) / 10;

  return (
    <figure className="chart time-chart" aria-label={title}>
      <figcaption className="chart-head">
        <span className="chart-title">
          {title} <span className="unit">{unit}</span>
        </span>
        <button type="button" className="chart-toggle" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>
          {asTable ? "Show chart" : "Show table"}
        </button>
      </figcaption>
      {asTable ? (
        <DataTable label={`${title}, all points`} headers={["Record", "Time (UTC)", `${title} (${unit})`]}>
          {points.map((point, i) => (
            <tr key={point.sequence}>
              <td className="num">{point.sequence}</td>
              <td className="num">{utc(point.time_ns) ?? "—"}</td>
              <td className="num">
                <Value shown={read(i)} />
              </td>
            </tr>
          ))}
        </DataTable>
      ) : plot === null ? (
        <p className="plot-none">No point of this series has a value, so there is no line to draw.</p>
      ) : (
        <>
          <div className="plot">
            {plot.marks.map((mark) => (
              <span key={mark} className="plot-mark" style={{ top: `${plot.y(mark)}%` }} aria-hidden="true">
                <span>{decimal(mark, "").text}</span>
              </span>
            ))}
            <div className="plot-area" onPointerMove={follow} onPointerDown={follow} onPointerLeave={() => setChosen(null)}>
              {plot.gaps.map((gap) => (
                <span
                  key={gap.from}
                  className="plot-gap"
                  style={{ left: `${gap.from / 10}%`, width: `${Math.max(gap.to - gap.from, 2) / 10}%` }}
                  aria-hidden="true"
                >
                  {gap.to - gap.from > 120 && <span>No value</span>}
                </span>
              ))}
              <svg viewBox={`0 0 ${WIDE} ${HIGH}`} preserveAspectRatio="none" aria-hidden="true" focusable="false">
                {plot.lines.map((line, i) => (
                  <path key={i} className={`plot-line plot-${tone}`} d={line} />
                ))}
              </svg>
              {at !== null && (
                <>
                  <span className="plot-cross" style={{ left: `${left}%` }} aria-hidden="true" />
                  <div className={`plot-tip${left > 60 ? " plot-tip-left" : ""}`} style={{ left: `${left}%` }} aria-hidden="true">
                    <strong>
                      <Value shown={read(at)} unit={unit} />
                    </strong>
                    <span>{utc(points[at].time_ns)}</span>
                    <span>Record {points[at].sequence}</span>
                  </div>
                </>
              )}
            </div>
          </div>
          <div className="plot-times" aria-hidden="true">
            {ticks.map((ns, i) => (
              <span key={i}>{i === 0 || day(ns) !== day(ticks[i - 1]) ? utc(ns) : utc(ns)?.slice(11)}</span>
            ))}
          </div>
          <div className="plot-range">
            {plot.gaps.length > 0 && <span className="plot-key">Shaded: no value</span>}
            <span aria-hidden="true">Step through the records</span>
            <input
              type="range"
              min={0}
              max={points.length - 1}
              value={at ?? points.length - 1}
              aria-label={`Read one point of ${title}`}
              aria-valuetext={`${utc(points[at ?? points.length - 1].time_ns)}: ${read(at ?? points.length - 1).text} ${unit}. ${read(at ?? points.length - 1).reason ?? ""}`}
              aria-describedby={summaryId}
              onChange={(event) => setChosen(Number(event.target.value))}
              onBlur={() => setChosen(null)}
            />
          </div>
        </>
      )}
      <p className="chart-caption" id={summaryId}>
        {describe(points, unit, thinned ? "drawn points" : "points")} {note}
      </p>
    </figure>
  );
}
