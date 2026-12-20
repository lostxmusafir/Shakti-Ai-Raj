"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { niceTicks, type ChartSpec } from "@/lib/chart";
import { columnDecimals, formatCompact, formatNumber, humanizeColumn } from "@/lib/format";

function BarChart({ spec, metric }: { spec: ChartSpec; metric: string }) {
  const values = spec.points.map((point) => point.values[metric] ?? 0);
  const decimals = columnDecimals(values);
  const high = Math.max(0, ...values);
  const low = Math.min(0, ...values);
  const span = high - low || 1;
  const zero = (-low / span) * 100;

  return (
    <div className="grid grid-cols-[minmax(4.5rem,max-content)_1fr] items-center gap-x-3 gap-y-1" role="list">
      {spec.points.map((point) => {
        const value = point.values[metric];
        const size = (Math.abs(value ?? 0) / span) * 100;
        const negative = (value ?? 0) < 0;
        const text = value === null ? "no value" : formatNumber(value, decimals);
        return (
          <div key={point.label} role="listitem" className="group contents" title={`${point.label}: ${text}`}>
            <span className="max-w-[11rem] truncate py-1 text-right text-[15px] text-soft group-hover:text-ink sm:max-w-[15rem]">{point.label}</span>
            {/* Room on the right keeps the value beside the longest bar. */}
            <div className="mr-24 h-full border-rule py-1" style={{ position: "relative" }}>
              <div className="absolute inset-y-0 border-l border-rule" style={{ left: `${zero}%` }} />
              <div
                className={`absolute top-1/2 h-5 -translate-y-1/2 bg-chart transition-opacity group-hover:opacity-80 ${negative ? "rounded-l" : "rounded-r"}`}
                style={{ left: `${negative ? zero - size : zero}%`, width: `${size}%`, minWidth: value ? 2 : 0 }}
              />
              <span
                className="figure absolute top-1/2 -translate-y-1/2 whitespace-nowrap pl-2 text-[15px]"
                style={{ left: `${negative ? zero : zero + size}%` }}
              >
                {text}
              </span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

const HEIGHT = 280;
const PAD = { top: 16, right: 20, bottom: 32, left: 60 };

function LineChart({ spec, metric }: { spec: ChartSpec; metric: string }) {
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    if (!frame.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(280, entry.contentRect.width)));
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, []);

  const points = spec.points;
  const values = points.map((point) => point.values[metric]);
  const present = values.filter((value): value is number => value !== null);
  const ticks = niceTicks(Math.min(...present), Math.max(...present));
  const [low, high] = [ticks[0], ticks[ticks.length - 1]];
  const inner = width - PAD.left - PAD.right;
  const x = (index: number) => PAD.left + (points.length === 1 ? inner / 2 : (index / (points.length - 1)) * inner);
  const y = (value: number) => PAD.top + (1 - (value - low) / (high - low)) * (HEIGHT - PAD.top - PAD.bottom);

  // A missing value breaks the line instead of being drawn as zero.
  let path = "";
  let pen = false;
  values.forEach((value, index) => {
    if (value === null) {
      pen = false;
      return;
    }
    path += `${pen ? "L" : "M"}${x(index).toFixed(1)} ${y(value).toFixed(1)}`;
    pen = true;
  });

  const label = (text: string) => text.replace(/[T ]00:00:00.*$/, "");
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(inner / 90))));
  const nearest = (event: PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const position = (((event.clientX - box.left) / box.width) * width - PAD.left) / inner;
    setActive(Math.max(0, Math.min(points.length - 1, Math.round(position * (points.length - 1)))));
  };
  const onKey = (event: KeyboardEvent) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    setActive((index) => Math.max(0, Math.min(points.length - 1, (index ?? -1) + step)));
  };
  const picked = active === null ? null : points[active];
  const pickedValue = active === null ? null : values[active];

  return (
    <div ref={frame} className="relative">
      <svg
        viewBox={`0 0 ${width} ${HEIGHT}`}
        width="100%"
        height={HEIGHT}
        role="img"
        tabIndex={0}
        aria-label={`${humanizeColumn(metric)} across ${points.length} points, from ${label(points[0].label)} to ${label(points[points.length - 1].label)}. Use the arrow keys to read values.`}
        onPointerMove={nearest}
        onPointerLeave={() => setActive(null)}
        onBlur={() => setActive(null)}
        onKeyDown={onKey}
        className="figure touch-pan-y select-none"
      >
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)} className="stroke-rule" strokeWidth={1} />
            <text x={PAD.left - 10} y={y(tick)} dy="0.35em" textAnchor="end" className="fill-faint text-[13px]">
              {formatCompact(tick)}
            </text>
          </g>
        ))}
        {points.map((point, index) =>
          index % every === 0 ? (
            <text
              key={point.label}
              x={x(index)}
              y={HEIGHT - 10}
              textAnchor={index === 0 ? "start" : index + every >= points.length ? "end" : "middle"}
              className="fill-faint text-[13px]"
            >
              {label(point.label)}
            </text>
          ) : null,
        )}
        {active !== null ? (
          <line x1={x(active)} x2={x(active)} y1={PAD.top} y2={HEIGHT - PAD.bottom} className="stroke-faint" strokeWidth={1} />
        ) : null}
        <path d={path} fill="none" className="stroke-chart" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {values.map((value, index) =>
          value !== null && (points.length <= 24 || index === active) ? (
            <circle key={index} cx={x(index)} cy={y(value)} r={index === active ? 5.5 : 4} className="fill-chart stroke-sheet" strokeWidth={2} />
          ) : null,
        )}
      </svg>
      {picked && active !== null ? (
        <div
          role="status"
          className="pointer-events-none absolute top-1 rounded-md border border-rule bg-sheet px-3 py-1.5 text-[15px] shadow-md shadow-ink/10"
          style={x(active) > width / 2 ? { right: width - x(active) + 10 } : { left: x(active) + 10 }}
        >
          <span className="figure block font-medium">{pickedValue === null ? "no value" : formatNumber(pickedValue as number)}</span>
          <span className="text-soft">{label(picked.label)}</span>
        </div>
      ) : null}
    </div>
  );
}

const PIE_COLORS = ["#1f6f5b", "#2f8f76", "#4da88f", "#75bea9", "#a3d3c4", "#6b7280", "#9ca3af", "#d1d5db"];

function PieChart({ spec, metric }: { spec: ChartSpec; metric: string }) {
  const positive = spec.points
    .map((point) => ({ label: point.label, value: point.values[metric] ?? 0 }))
    .filter((item) => item.value > 0);
  const total = positive.reduce((sum, item) => sum + item.value, 0);
  if (!total) {
    return <p className="py-6 text-soft">Pie charts need positive values.</p>;
  }
  const radius = 84;
  const cx = 100;
  const cy = 100;
  const slices = positive.reduce<{ label: string; value: number; portion: number; d: string; color: string; endAngle: number }[]>((acc, item, idx) => {
    const startAngle = acc.length ? acc[acc.length - 1].endAngle : -Math.PI / 2;
    const portion = item.value / total;
    const endAngle = startAngle + portion * Math.PI * 2;
    const x1 = cx + radius * Math.cos(startAngle);
    const y1 = cy + radius * Math.sin(startAngle);
    const x2 = cx + radius * Math.cos(endAngle);
    const y2 = cy + radius * Math.sin(endAngle);
    const largeArc = portion > 0.5 ? 1 : 0;
    const d = positive.length === 1
      ? `M ${cx} ${cy - radius} A ${radius} ${radius} 0 1 1 ${cx - 0.01} ${cy - radius} Z`
      : `M ${cx} ${cy} L ${x1.toFixed(2)} ${y1.toFixed(2)} A ${radius} ${radius} 0 ${largeArc} 1 ${x2.toFixed(2)} ${y2.toFixed(2)} Z`;
    return [...acc, { ...item, portion, d, color: PIE_COLORS[idx % PIE_COLORS.length], endAngle }];
  }, []);

  return (
    <div className="flex flex-wrap items-center gap-6">
      <svg viewBox="0 0 200 200" width={200} height={200} role="img" aria-label={`Share of ${humanizeColumn(metric)} by ${humanizeColumn(spec.labelKey)}`}>
        {slices.map((slice) => (
          <path key={slice.label} d={slice.d} fill={slice.color} stroke="rgb(var(--sheet))" strokeWidth={2}>
            <title>{`${slice.label}: ${formatNumber(slice.value)} (${(slice.portion * 100).toFixed(1)}%)`}</title>
          </path>
        ))}
      </svg>
      <ul className="min-w-[12rem] flex-1 space-y-1.5 text-[15px]">
        {slices.map((slice) => (
          <li key={slice.label} className="flex items-center gap-2">
            <span className="size-3 shrink-0 rounded-sm" style={{ backgroundColor: slice.color }} aria-hidden="true" />
            <span className="min-w-0 flex-1 truncate">{slice.label}</span>
            <span className="figure text-soft">{(slice.portion * 100).toFixed(1)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Chart({ spec }: { spec: ChartSpec }) {
  const [metric, setMetric] = useState(spec.metricKeys[0]);
  const [mode, setMode] = useState<"bar" | "line" | "pie">(spec.kind);
  const [topN, setTopN] = useState<number>(Math.min(spec.points.length, 30));
  const shownSpec: ChartSpec =
    topN < spec.points.length ? { ...spec, points: spec.points.slice(0, topN) } : spec;
  const canPie = shownSpec.points.every((point) => (point.values[metric] ?? 0) >= 0) && shownSpec.points.length <= 12;

  return (
    <figure className="p-4">
      <figcaption className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-2">
        {spec.metricKeys.length > 1 ? (
          <select value={metric} onChange={(event) => setMetric(event.target.value)} aria-label="Measure to draw" className="field h-9 w-auto pr-8 font-medium">
            {spec.metricKeys.map((key) => (
              <option key={key} value={key}>
                {humanizeColumn(key)}
              </option>
            ))}
          </select>
        ) : (
          <span className="font-medium">{humanizeColumn(metric)}</span>
        )}
        <span className="text-soft">by {humanizeColumn(spec.labelKey).toLowerCase()}</span>
        <div className="ml-auto flex flex-wrap items-center gap-2" role="group" aria-label="Chart controls">
          {spec.points.length > 3 ? (
            <label className="flex items-center gap-1.5 text-[14px] text-soft">
              <span>Top {topN}</span>
              <input
                type="range"
                min={2}
                max={spec.points.length}
                value={topN}
                onChange={(event) => setTopN(Number(event.target.value))}
                aria-label="Number of items shown"
                className="w-20 accent-brand"
              />
            </label>
          ) : null}
          <div className="flex rounded-md border border-rule bg-paper p-0.5 text-[13px]">
            {(["bar", "line", "pie"] as const).map((kind) => {
              const disabled = kind === "pie" && !canPie;
              return (
                <button
                  key={kind}
                  type="button"
                  disabled={disabled}
                  aria-pressed={mode === kind}
                  onClick={() => setMode(kind)}
                  className={`rounded px-2 py-0.5 capitalize transition-colors disabled:opacity-40 ${
                    mode === kind ? "bg-sheet font-medium text-ink shadow-sm" : "text-soft hover:text-ink"
                  }`}
                >
                  {kind}
                </button>
              );
            })}
          </div>
        </div>
      </figcaption>
      {mode === "line" ? (
        <LineChart spec={shownSpec} metric={metric} />
      ) : mode === "pie" && canPie ? (
        <PieChart spec={shownSpec} metric={metric} />
      ) : (
        <BarChart spec={shownSpec} metric={metric} />
      )}
    </figure>
  );
}
