import { useEffect, useRef } from "react";
import * as d3 from "d3";
import type { Build } from "../types";

interface Props {
  builds: Build[];
  bucketDays?: number;
}

interface Bucket {
  date: Date;
  total: number;
  failed: number;
}

function bucketBuilds(builds: Build[], bucketDays: number): Bucket[] {
  const completed = builds.filter((b) => b.finished_at && (b.status === "success" || b.status === "failure"));
  if (completed.length === 0) return [];

  const sorted = [...completed].sort((a, b) => new Date(a.finished_at!).getTime() - new Date(b.finished_at!).getTime());
  const bucketMs = bucketDays * 24 * 60 * 60 * 1000;
  const buckets = new Map<number, Bucket>();

  for (const build of sorted) {
    const ts = new Date(build.finished_at!).getTime();
    const bucketKey = Math.floor(ts / bucketMs) * bucketMs;
    if (!buckets.has(bucketKey)) {
      buckets.set(bucketKey, { date: new Date(bucketKey), total: 0, failed: 0 });
    }
    const bucket = buckets.get(bucketKey)!;
    bucket.total += 1;
    if (build.status === "failure") bucket.failed += 1;
  }

  return Array.from(buckets.values()).sort((a, b) => a.date.getTime() - b.date.getTime());
}

/** Line chart of failure RATE (not raw count) over time -- raw failure
 * counts are misleading when build volume itself varies week to week. */
export function FailureTrendChart({ builds, bucketDays = 7 }: Props) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const buckets = bucketBuilds(builds, bucketDays);
    const svgEl = svgRef.current;
    const container = containerRef.current;
    if (!svgEl || !container) return;

    const width = container.clientWidth || 600;
    const height = 220;
    const margin = { top: 16, right: 16, bottom: 28, left: 40 };

    const svg = d3.select(svgEl);
    svg.selectAll("*").remove();
    svg.attr("width", width).attr("height", height);

    if (buckets.length < 2) {
      svg
        .append("text")
        .attr("x", width / 2)
        .attr("y", height / 2)
        .attr("text-anchor", "middle")
        .attr("fill", "var(--text-faint)")
        .attr("font-size", 13)
        .text("Not enough completed builds yet to chart a trend.");
      return;
    }

    const x = d3
      .scaleTime()
      .domain(d3.extent(buckets, (d) => d.date) as [Date, Date])
      .range([margin.left, width - margin.right]);

    const y = d3.scaleLinear().domain([0, 1]).range([height - margin.bottom, margin.top]);

    const line = d3
      .line<Bucket>()
      .x((d) => x(d.date))
      .y((d) => y(d.total > 0 ? d.failed / d.total : 0))
      .curve(d3.curveMonotoneX);

    const area = d3
      .area<Bucket>()
      .x((d) => x(d.date))
      .y0(height - margin.bottom)
      .y1((d) => y(d.total > 0 ? d.failed / d.total : 0))
      .curve(d3.curveMonotoneX);

    svg
      .append("g")
      .attr("transform", `translate(0,${height - margin.bottom})`)
      .call(d3.axisBottom(x).ticks(Math.min(buckets.length, 6)).tickFormat(d3.timeFormat("%b %d") as any))
      .call((g) => g.selectAll("text").attr("fill", "var(--text-muted)").attr("font-size", 11))
      .call((g) => g.selectAll("line, path").attr("stroke", "var(--border)"));

    svg
      .append("g")
      .attr("transform", `translate(${margin.left},0)`)
      .call(d3.axisLeft(y).ticks(5).tickFormat(d3.format(".0%")))
      .call((g) => g.selectAll("text").attr("fill", "var(--text-muted)").attr("font-size", 11))
      .call((g) => g.selectAll("line, path").attr("stroke", "var(--border)"));

    svg
      .append("path")
      .datum(buckets)
      .attr("fill", "var(--status-failure)")
      .attr("fill-opacity", 0.08)
      .attr("d", area);

    svg
      .append("path")
      .datum(buckets)
      .attr("fill", "none")
      .attr("stroke", "var(--status-failure)")
      .attr("stroke-width", 2)
      .attr("d", line);

    svg
      .selectAll(".dot")
      .data(buckets)
      .join("circle")
      .attr("cx", (d) => x(d.date))
      .attr("cy", (d) => y(d.total > 0 ? d.failed / d.total : 0))
      .attr("r", 3)
      .attr("fill", "var(--status-failure)")
      .append("title")
      .text((d) => `${d.date.toDateString()}: ${d.failed}/${d.total} failed`);
  }, [builds, bucketDays]);

  return (
    <div ref={containerRef} style={{ width: "100%" }}>
      <svg ref={svgRef} />
    </div>
  );
}
