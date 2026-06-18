import { useEffect, useRef } from "react";
import * as d3 from "d3";
import type { ErrorCluster } from "../types";

interface Props {
  clusters: ErrorCluster[];
  onSelectCluster?: (cluster: ErrorCluster) => void;
}

/** Horizontal bars (not vertical) deliberately -- cluster labels are full
 * sentences/error messages, which need the width a vertical-bar chart's
 * x-axis labels can't give them without truncating into uselessness. */
export function ErrorClusterChart({ clusters, onSelectCluster }: Props) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const svgEl = svgRef.current;
    const container = containerRef.current;
    if (!svgEl || !container) return;

    const top = [...clusters].sort((a, b) => b.occurrence_count - a.occurrence_count).slice(0, 8);
    const width = container.clientWidth || 600;
    const barHeight = 28;
    const margin = { top: 8, right: 40, bottom: 8, left: 12 };
    const height = top.length * barHeight + margin.top + margin.bottom;

    const svg = d3.select(svgEl);
    svg.selectAll("*").remove();
    svg.attr("width", width).attr("height", height);

    if (top.length === 0) {
      svg
        .append("text")
        .attr("x", width / 2)
        .attr("y", 40)
        .attr("text-anchor", "middle")
        .attr("fill", "var(--text-faint)")
        .attr("font-size", 13)
        .text("No error clusters yet -- run recompute after a sync with some failures.");
      return;
    }

    const labelWidth = Math.min(width * 0.45, 320);
    const barAreaStart = margin.left + labelWidth;
    const barAreaWidth = width - barAreaStart - margin.right;

    const x = d3
      .scaleLinear()
      .domain([0, d3.max(top, (d) => d.occurrence_count) ?? 1])
      .range([0, barAreaWidth]);

    const rows = svg
      .selectAll(".row")
      .data(top)
      .join("g")
      .attr("class", "row")
      .attr("transform", (_, i) => `translate(0, ${margin.top + i * barHeight})`)
      .style("cursor", onSelectCluster ? "pointer" : "default")
      .on("click", (_, d) => onSelectCluster?.(d));

    rows
      .append("text")
      .attr("x", margin.left)
      .attr("y", barHeight / 2)
      .attr("dy", "0.32em")
      .attr("fill", "var(--text-primary)")
      .attr("font-size", 12)
      .attr("font-family", "var(--font-mono)")
      .text((d) => (d.label.length > 42 ? d.label.slice(0, 42) + "\u2026" : d.label));

    rows
      .append("rect")
      .attr("x", barAreaStart)
      .attr("y", 4)
      .attr("height", barHeight - 10)
      .attr("rx", 3)
      .attr("fill", "var(--accent)")
      .attr("fill-opacity", 0.7)
      .attr("width", 0)
      .transition()
      .duration(400)
      .attr("width", (d) => x(d.occurrence_count));

    rows
      .append("text")
      .attr("x", (d) => barAreaStart + x(d.occurrence_count) + 8)
      .attr("y", barHeight / 2)
      .attr("dy", "0.32em")
      .attr("fill", "var(--text-muted)")
      .attr("font-size", 11)
      .attr("font-family", "var(--font-mono)")
      .text((d) => d.occurrence_count);
  }, [clusters, onSelectCluster]);

  return (
    <div ref={containerRef} style={{ width: "100%" }}>
      <svg ref={svgRef} />
    </div>
  );
}
