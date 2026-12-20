import { useEffect, useRef, useState } from "react";

const H = 170, TOP = 14, BOTTOM = 24, LEFT = 66, RIGHT = 58;
const clock = (t) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const clockSec = (t) => new Date(t).toLocaleTimeString();

/** One measure over time, with its alert limit and the periods when an incident was open. */
export default function Chart({ title, points, field, limit, limitName, format, ticksFor, incidents }) {
  const box = useRef(null);
  const [width, setWidth] = useState(600);
  const [hover, setHover] = useState(null);

  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setWidth(e.contentRect.width));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  const known = points.filter((p) => p[field] !== null);
  const ticks = ticksFor(Math.max(limit * 1.6, ...known.map((p) => p[field])));
  const top = ticks.at(-1);
  const t0 = points.length ? +new Date(points[0].t) : 0;
  const t1 = points.length ? +new Date(points.at(-1).t) : 1;
  const x = (t) => LEFT + ((+new Date(t) - t0) / Math.max(t1 - t0, 1)) * (width - LEFT - RIGHT);
  const y = (v) => TOP + (1 - v / top) * (H - TOP - BOTTOM);
  const inPlot = (v) => Math.min(Math.max(v, LEFT), width - RIGHT);

  // A new "M" after every gap, so missing data is never drawn as a line.
  let pen = "M";
  const path = points.map((p) => {
    if (p[field] === null) { pen = "M"; return ""; }
    const step = `${pen}${x(p.t)} ${y(p[field])}`;
    pen = "L";
    return step;
  }).join("");
  const last = known.at(-1);
  const at = hover === null ? null : points[hover];

  function move(e) {
    const px = e.clientX - box.current.getBoundingClientRect().left;
    const i = Math.round(((px - LEFT) / (width - LEFT - RIGHT)) * (points.length - 1));
    setHover(Math.min(Math.max(i, 0), points.length - 1));
  }

  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <div ref={box} className="plot" onPointerMove={points.length ? move : undefined} onPointerLeave={() => setHover(null)}>
        <svg width={width} height={H} role="img" aria-label={`${title}. Latest ${last ? format(last[field]) : "unknown"}, limit ${format(limit)}.`}>
          {incidents.map((i) => {
            const from = inPlot(x(i.opened_at)), to = inPlot(i.resolved_at ? x(i.resolved_at) : width - RIGHT);
            return to > from && <rect key={i.id} className="incident-band" x={from} y={TOP} width={to - from} height={H - TOP - BOTTOM} />;
          })}
          {ticks.map((v) => (
            <g key={v}>
              <line className="grid" x1={LEFT} x2={width - RIGHT} y1={y(v)} y2={y(v)} />
              <text className="tick" x={LEFT - 8} y={y(v) + 4} textAnchor="end">{format(v)}</text>
            </g>
          ))}
          {points.length > 0 && [0, 0.5, 1].map((f) => {
            const t = t0 + f * (t1 - t0);
            return <text key={f} className="tick" x={x(t)} y={H - 6} textAnchor={["start", "middle", "end"][f * 2]}>{clock(t)}</text>;
          })}
          <line className="limit" x1={LEFT} x2={width - RIGHT} y1={y(limit)} y2={y(limit)} />
          <text className="tick" x={LEFT + 6} y={y(limit) - 6}>{limitName} {format(limit)}</text>
          <path className="trace" d={path} />
          {last && <circle className="dot" cx={x(last.t)} cy={y(last[field])} r="4.5" />}
          {last && <text className="latest" x={width - RIGHT + 10} y={y(last[field]) + 4}>{format(last[field])}</text>}
          {at && <line className="crosshair" x1={x(at.t)} x2={x(at.t)} y1={TOP} y2={H - BOTTOM} />}
          {at && at[field] !== null && <circle className="dot" cx={x(at.t)} cy={y(at[field])} r="4.5" />}
        </svg>
        {at && (
          <div className="tip" style={{ left: Math.min(Math.max(x(at.t) + 12, 0), width - 170) }}>
            <strong>{at[field] === null ? "No requests" : format(at[field])}</strong>
            <span>{clockSec(at.t)}, {at.requests} requests</span>
            <span>{limitName} {format(limit)}</span>
          </div>
        )}
      </div>
    </figure>
  );
}
