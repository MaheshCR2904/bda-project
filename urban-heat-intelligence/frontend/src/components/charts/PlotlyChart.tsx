import Plotly from "plotly.js-dist-min";
import createPlotlyComponent from "react-plotly.js/factory";
import type { Data, Layout } from "plotly.js";

const Plot = createPlotlyComponent(Plotly);

interface PlotlyChartProps {
  title: string;
  data: Data[];
  layout?: Partial<Layout>;
  height?: number;
}

export function PlotlyChart({ title, data, layout, height = 300 }: PlotlyChartProps) {
  return (
    <div className="rounded-xl border border-gis-border bg-gis-panel/90 p-4 shadow-panel">
      <h3 className="mb-2 text-sm font-semibold text-gis-text">{title}</h3>
      <Plot
        data={data}
        layout={{
          autosize: true,
          height,
          margin: { l: 48, r: 20, t: 16, b: 48 },
          paper_bgcolor: "rgba(0,0,0,0)",
          plot_bgcolor: "rgba(15,22,36,0.5)",
          font: { color: "#e6edf7", family: "Inter, system-ui, sans-serif", size: 11 },
          xaxis: {
            gridcolor: "#24324d",
            zerolinecolor: "#24324d",
          },
          yaxis: {
            gridcolor: "#24324d",
            zerolinecolor: "#24324d",
          },
          ...layout,
        }}
        config={{
          responsive: true,
          displayModeBar: true,
          displaylogo: false,
        }}
        useResizeHandler
        style={{ width: "100%", height: `${height}px` }}
      />
    </div>
  );
}
