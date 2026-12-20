import { cn } from "@/lib/cn";

const BLADE = "M0 0C-7.5-4-8.5-12.5 0-18.5C8.5-12.5 7.5-4 0 0Z";
const RIBS = "M0-1.5V-16M0-6 -3.6-9.2M0-6 3.6-9.2M0-10.5-2.8-13M0-10.5 2.8-13";

/**
 * The working mark, in the text colour only: a seed in the ground splits, a stem climbs
 * out of it, two leaves unfurl from their folded buds and the whole plant sways in a
 * breeze with specks of pollen lifting off, then it settles back into the soil and starts
 * again. `still` shows it fully grown, for when the work is waiting on the person.
 */
export function Leaf({ still = false, className }: { still?: boolean; className?: string }) {
  return (
    <svg viewBox="0 0 48 48" className={cn("leaf size-8 overflow-visible text-ink", still && "leaf-still", className)} aria-hidden="true">
      <path d="M7 44.5H41" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" opacity=".55" />
      <path className="leaf-soil" d="M17 44.5C19 42.6 22 42 24 42S29 42.6 31 44.5Z" fill="currentColor" opacity=".55" />
      <ellipse className="leaf-seed" cx="24" cy="42.6" rx="2.4" ry="1.6" fill="currentColor" />
      <g className="leaf-wind">
        <path className="leaf-stem" pathLength={100} d="M24 43C24.4 37 23 32 24.4 27C25.6 22.8 24.2 19.5 24.6 15.5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" />
        <g transform="translate(24 31) rotate(-62)">
          <g className="leaf-flutter leaf-flutter-a">
            <g className="leaf-blade leaf-blade-a">
              <path d={BLADE} fill="currentColor" />
              <path d={RIBS} fill="none" stroke="rgb(var(--sheet))" strokeWidth=".8" strokeLinecap="round" opacity=".8" />
            </g>
          </g>
        </g>
        <g transform="translate(24.4 22.5) rotate(58)">
          <g className="leaf-flutter leaf-flutter-b">
            <g className="leaf-blade leaf-blade-b">
              <path d={BLADE} fill="currentColor" />
              <path d={RIBS} fill="none" stroke="rgb(var(--sheet))" strokeWidth=".8" strokeLinecap="round" opacity=".8" />
            </g>
          </g>
        </g>
        <g transform="translate(24.6 15.5) rotate(8)">
          <g className="leaf-blade leaf-blade-c">
            <path d="M0 0C-3-1.6-3.4-5.4 0-8C3.4-5.4 3-1.6 0 0Z" fill="currentColor" />
          </g>
        </g>
      </g>
      <circle className="leaf-speck leaf-speck-a" cx="13" cy="20" r=".9" fill="currentColor" />
      <circle className="leaf-speck leaf-speck-b" cx="36" cy="14" r=".8" fill="currentColor" />
      <circle className="leaf-speck leaf-speck-c" cx="31" cy="26" r=".7" fill="currentColor" />
    </svg>
  );
}

/** Whole-page or section loading. */
export function LeafLoader({ label, className }: { label: string; className?: string }) {
  return (
    <div role="status" className={cn("flex flex-col items-center gap-4", className)}>
      <Leaf className="size-14" />
      <p className="text-soft">{label}</p>
    </div>
  );
}
