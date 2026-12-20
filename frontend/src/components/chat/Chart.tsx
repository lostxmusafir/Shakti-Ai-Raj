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

export function Chart({ spec }: { spec: ChartSpec }) {
  const [metric, setMetric] = useState(spec.metricKeys[0]);
  return (
    <figure className="p-4">
      <figcaption className="mb-3 flex flex-wrap items-center gap-x-2 gap-y-1">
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
      </figcaption>
      {spec.kind === "line" ? <LineChart spec={spec} metric={metric} /> : <BarChart spec={spec} metric={metric} />}
    </figure>
  );
}
