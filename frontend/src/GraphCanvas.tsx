import cytoscape from "cytoscape";
import fcose from "cytoscape-fcose";
import { type Ref, useEffect, useImperativeHandle, useRef } from "react";
import type { GraphEdge, GraphNode } from "./api";
import { FONT_PX, LABEL_MAX_PX, labelsThatFit } from "./labels";
import { relationLabel } from "./text";
import { reducedMotion, type Theme } from "./theme";
import { colourOf, GROUP_COLOURS, lookOf, NO_GROUP } from "./types";

cytoscape.use(fcose);

export interface CanvasHandle {
  fit: () => void;
  zoom: (factor: number) => void;
  reset: () => void;
}

interface Props {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selected: string | null;
  groups: Map<string, number> | null; // community id -> number, when colouring by community
  theme: Theme;
  onSelect: (s: { entity?: string; edge?: string } | null) => void;
  ref: Ref<CanvasHandle>;
}

const INK: Record<Theme, { text: string; halo: string; line: string; dispute: string }> = {
  light: { text: "#18242d", halo: "#fafbfc", line: "#8d9aa4", dispute: "#b3312c" },
  dark: { text: "#e3e9ec", halo: "#1e272e", line: "#667681", dispute: "#ff9a8f" },
};

function stylesheet(theme: Theme): cytoscape.StylesheetJson {
  const ink = INK[theme];
  return [
    {
      selector: "node",
      style: {
        width: "data(size)",
        height: "data(size)",
        "background-color": "data(colour)",
        "font-family": '"Atkinson Hyperlegible Next Variable", system-ui, sans-serif',
        color: ink.text,
        "text-valign": "bottom",
        "text-wrap": "ellipsis",
        "text-outline-color": ink.halo,
      },
    },
    { selector: "node[points]", style: { shape: "polygon", "shape-polygon-points": "data(points)" as never } },
    {
      selector: "edge",
      style: {
        label: "data(label)",
        width: "data(width)",
        "line-color": ink.line,
        "target-arrow-color": ink.line,
        "target-arrow-shape": "triangle",
        "arrow-scale": 0.8,
        "curve-style": "bezier",
        "font-family": '"Atkinson Hyperlegible Next Variable", system-ui, sans-serif',
        "font-size": 9,
        "min-zoomed-font-size": 9,
        color: ink.text,
        "text-rotation": "autorotate",
        "text-outline-color": ink.halo,
        "text-outline-width": 2,
      },
    },
    { selector: 'edge[status = "disputed"]', style: { "line-style": "dashed", "line-color": ink.dispute, "target-arrow-color": ink.dispute } },
    { selector: 'edge[status = "superseded"]', style: { "line-style": "dotted" } },
    { selector: ".faded", style: { opacity: 0.22 } },
    { selector: "node.chosen", style: { "border-width": 3, "border-color": ink.text, "border-opacity": 1, "font-weight": "bold", "z-index": 10 } },
    { selector: "edge.chosen", style: { "line-color": ink.text, "target-arrow-color": ink.text, "z-index": 10, "min-zoomed-font-size": 0 } },
  ];
}

/** Names as many entities as fit, in the same size on the screen at every zoom. */
function drawLabels(cy: cytoscape.Core) {
  const perPixel = 1 / cy.zoom();
  const chosen = cy.nodes(".chosen");
  const spots = cy.nodes().map((n) => {
    const at = n.renderedPosition();
    return { id: n.id(), text: n.data("label") as string, x: at.x, y: at.y + n.renderedHeight() / 2, rank: n.data("degree") as number };
  });
  const named = labelsThatFit(spots, chosen.nonempty() ? chosen.first().id() : null);
  cy.batch(() => {
    cy.nodes().forEach((n) => {
      n.style(
        named.has(n.id())
          ? { label: n.data("label"), "font-size": FONT_PX * perPixel, "text-margin-y": 3 * perPixel, "text-max-width": `${LABEL_MAX_PX * perPixel}px`, "text-outline-width": 2 * perPixel }
          : { label: "" },
      );
    });
  });
}

const layout = (animateFrom: boolean) =>
  ({ name: "fcose", animate: false, randomize: !animateFrom, nodeSeparation: 90, idealEdgeLength: 95, nodeRepulsion: 9000, packComponents: true, padding: 45 }) as unknown as cytoscape.LayoutOptions;

export function GraphCanvas({ nodes, edges, selected, groups, theme, onSelect, ref }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);
  const select = useRef(onSelect);
  select.current = onSelect;

  useEffect(() => {
    const cy = cytoscape({ container: box.current, minZoom: 0.1, maxZoom: 4, boxSelectionEnabled: false, autounselectify: true });
    cyRef.current = cy;
    cy.on("tap", (e) => {
      if (e.target === cy) select.current(null);
      else if (e.target.isNode()) select.current({ entity: e.target.id() });
      else select.current({ edge: e.target.id() });
    });
    let frame = 0;
    cy.on("zoom layoutstop free", () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => drawLabels(cy));
    });
    cy.on("mouseover", "node, edge", () => box.current?.classList.add("over"));
    cy.on("mouseout", "node, edge", () => box.current?.classList.remove("over"));
    return () => {
      cancelAnimationFrame(frame);
      cyRef.current = null;
      cy.destroy();
    };
  }, []);

  // Elements: keep positions of nodes that stay, so expanding does not scramble the map.
  useEffect(() => {
    const cy = cyRef.current!;
    const keep = new Set([...nodes, ...edges].map((x) => x.id));
    const ids = new Set(nodes.map((n) => n.id));
    const kept = cy.nodes().filter((n) => keep.has(n.id())).length;
    let changed = false;
    cy.batch(() => {
      cy.elements().filter((el) => !keep.has(el.id())).remove();
      for (const n of nodes) {
        if (cy.getElementById(n.id).nonempty()) continue;
        changed = true;
        const points = lookOf(n.type).points;
        const anchor = edges.map((e) => (e.source === n.id ? e.target : e.target === n.id ? e.source : null)).find((o) => o && cy.getElementById(o).nonempty());
        const at = anchor && kept ? cy.getElementById(anchor).position() : undefined;
        cy.add({
          group: "nodes",
          data: { id: n.id, name: n.name, label: n.name, colour: NO_GROUP.light, type: n.type, community: n.community_id, degree: n.degree, size: Math.min(46, 14 + 6 * Math.sqrt(n.degree)), ...(points && { points: points.join(" ") }) },
          ...(at && { position: { x: at.x + Math.random() * 60 - 30, y: at.y + Math.random() * 60 - 30 } }),
        });
      }
      for (const e of edges) {
        if (cy.getElementById(e.id).nonempty() || !ids.has(e.source) || !ids.has(e.target)) continue;
        cy.add({ group: "edges", data: { id: e.id, source: e.source, target: e.target, status: e.status, label: relationLabel(e.relation), width: Math.min(5, 1 + Math.log2(Math.max(1, e.support))) } });
      }
    });
    if (changed && cy.nodes().nonempty()) cy.layout(layout(kept > 0)).run();
  }, [nodes, edges]);

  useEffect(() => {
    const cy = cyRef.current!;
    cy.batch(() => {
      cy.nodes().forEach((n) => {
        const group = groups?.get(n.data("community"));
        const colour = !groups ? colourOf(n.data("type"), theme) : group === undefined ? NO_GROUP[theme] : GROUP_COLOURS[theme][group - 1];
        n.data({ colour: colour ?? NO_GROUP[theme], label: group === undefined ? n.data("name") : `${n.data("name")} (${group})` });
      });
      cy.style(stylesheet(theme));
    });
    drawLabels(cy);
  }, [nodes, edges, groups, theme]);

  useEffect(() => {
    const cy = cyRef.current!;
    cy.elements().removeClass("faded chosen");
    const el = selected ? cy.getElementById(selected) : cy.collection();
    if (el.empty()) return drawLabels(cy);
    const near: cytoscape.CollectionReturnValue = el.group() === "nodes" ? el.closedNeighborhood() : el.union(cy.edges(`[id = ${JSON.stringify(selected)}]`).connectedNodes());
    cy.elements().not(near).addClass("faded");
    el.addClass("chosen");
    drawLabels(cy);
    const view = cy.extent();
    const b = el.boundingBox();
    const visible = b.x1 >= view.x1 && b.x2 <= view.x2 && b.y1 >= view.y1 && b.y2 <= view.y2;
    if (visible && cy.zoom() > 0.6) return;
    const target = { center: { eles: el }, zoom: Math.max(cy.zoom(), 0.9) };
    if (reducedMotion()) cy.zoom(target.zoom).center(el);
    else cy.animate(target, { duration: 250 });
  }, [selected, nodes, edges]);

  useImperativeHandle(ref, () => ({
    fit: () => cyRef.current?.fit(undefined, 45),
    zoom: (factor) => {
      const cy = cyRef.current;
      cy?.zoom({ level: cy.zoom() * factor, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
    },
    reset: () => cyRef.current?.layout(layout(false)).run(),
  }));

  return <div ref={box} className="canvas" role="img" aria-label={`Map of ${nodes.length} entities and ${edges.length} relationships. Choose List for a version that works with a keyboard or screen reader.`} />;
}
