"use client";

// MapLibre basemap centred on India with one circle per state. Browser-only: load it through
// IndiaMapClient (dynamic import, ssr: false), because MapLibre reads window at import time.

import { useEffect, useRef } from "react";
import { Map as MapLibreMap, Popup, setWorkerUrl, type StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { mapFeatures, type MapPoint } from "@/lib/geo";
import { useT, type TFunction } from "@/lib/i18n";

// Turbopack does not bundle MapLibre's worker, so it is served from public/. Copy it again from
// node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs whenever maplibre-gl is upgraded.
setWorkerUrl("/maplibre-gl-worker.mjs");
const SOURCE = "states";
const LAYER = "states-circles";
const BOUNDARY_SOURCE = "india-boundary";

// Inline style with no external tiles. The only data is the India outline served from public/.
// Circles for states are added on top once the map loads.
const STYLE: StyleSpecification = {
  version: 8,
  sources: {
    [BOUNDARY_SOURCE]: {
      type: "geojson",
      data: "/india-boundary.geojson",
    },
  },
  layers: [
    { id: "background", type: "background", paint: { "background-color": "#e4e1da" } },
    {
      id: "india-fill",
      type: "fill",
      source: BOUNDARY_SOURCE,
      paint: { "fill-color": "#edebe6" },
    },
    {
      id: "india-outline",
      type: "line",
      source: BOUNDARY_SOURCE,
      paint: { "line-color": "#6b6962", "line-width": 1 },
    },
  ],
};

// The whole outline, from Indira Point to the northern tip of Ladakh, so every region is in view.
const INDIA_BOUNDS: [[number, number], [number, number]] = [
  [68, 6.5],
  [97.5, 37.2],
];

// India with a wide margin, so the map cannot be panned into empty space. It must be much wider than
// INDIA_BOUNDS: a wide map showing all of India from north to south spans about 60 degrees of longitude,
// and narrower limits would force MapLibre to zoom in and cut off Ladakh and Jammu and Kashmir.
const MAX_BOUNDS: [[number, number], [number, number]] = [
  [45, -2],
  [120, 44],
];

export default function IndiaMap({ points, height = 420 }: { points: MapPoint[]; height?: number }) {
  const t = useT();
  // The map is built once; the popup reads the current translation through this ref.
  const tRef = useRef<TFunction>(t);
  useEffect(() => {
    tRef.current = t;
  }, [t]);
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const loadedRef = useRef(false);
  const pointsRef = useRef(points);

  // Create the map once.
  useEffect(() => {
    if (!containerRef.current) return;
    const map = new MapLibreMap({
      container: containerRef.current,
      style: STYLE,
      bounds: INDIA_BOUNDS,
      fitBoundsOptions: { padding: 12 },
      minZoom: 2,
      maxBounds: MAX_BOUNDS,
      attributionControl: { compact: true },
    });
    mapRef.current = map;

    map.on("load", () => {
      loadedRef.current = true;
      map.addSource(SOURCE, { type: "geojson", data: mapFeatures(pointsRef.current) });
      map.addLayer({
        id: LAYER,
        type: "circle",
        source: SOURCE,
        paint: {
          "circle-radius": ["get", "radius"],
          // Colour by share of pages compromised: green (clean) to red (heavily compromised).
          "circle-color": [
            "interpolate",
            ["linear"],
            ["get", "rate"],
            0,
            "#2f8f5b",
            0.05,
            "#ffb443",
            0.2,
            "#ff4f1a",
          ],
          "circle-opacity": 0.75,
          "circle-stroke-color": "#050506",
          "circle-stroke-width": 1,
        },
      });

      map.on("click", LAYER, (e) => {
        const f = e.features?.[0];
        if (!f || f.geometry.type !== "Point") return;
        const p = f.properties as { name: string; scanned: number; compromised: number; rate: number };
        // Built with textContent so state names from the API are never parsed as HTML.
        const box = document.createElement("div");
        box.className = "text-xs";
        const title = document.createElement("strong");
        title.textContent = String(p.name);
        const body = document.createElement("div");
        body.textContent = tRef.current("map.popup", { scanned: p.scanned, compromised: p.compromised, rate: (p.rate * 100).toFixed(1) });
        box.append(title, body);
        new Popup({ closeButton: true }).setLngLat(f.geometry.coordinates as [number, number]).setDOMContent(box).addTo(map);
      });
      map.on("mouseenter", LAYER, () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", LAYER, () => (map.getCanvas().style.cursor = ""));
    });

    return () => {
      loadedRef.current = false;
      mapRef.current = null;
      map.remove();
    };
  }, []);

  // Push new counts into the existing source without rebuilding the map.
  useEffect(() => {
    pointsRef.current = points;
    const map = mapRef.current;
    if (!map || !loadedRef.current) return;
    const source = map.getSource(SOURCE);
    if (source && "setData" in source) {
      (source as { setData: (d: ReturnType<typeof mapFeatures>) => void }).setData(mapFeatures(points));
    }
  }, [points]);

  return (
    <div className="space-y-2">
      <div
        ref={containerRef}
        style={{ height }}
        className="kv-inset w-full overflow-hidden"
        role="img"
        aria-label={t("map.aria")}
      />
      <p className="text-[12.5px] text-mute">
        {t("map.note")}
      </p>
      <p className="text-[11px] text-mute">{t("map.boundary")}</p>
    </div>
  );
}
