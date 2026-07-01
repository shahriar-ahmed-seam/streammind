import React from "react";
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";

interface MetricsChartProps {
  type: "line" | "bar";
  data: Array<Record<string, number | string>>;
  lines?: Array<{ key: string; color: string; label?: string }>;
  xKey?: string;
  title?: string;
  yLabel?: string;
  height?: number;
}

const COLORS = ["#6366f1", "#22d3ee", "#8b5cf6", "#f43f5e", "#f59e0b"];

const tooltipStyle = {
  fontSize: 12,
  borderRadius: 12,
  border: "1px solid rgba(255,255,255,0.08)",
  background: "rgba(16,16,29,0.92)",
  backdropFilter: "blur(8px)",
  color: "#e2e8f0",
  boxShadow: "0 12px 32px -12px rgba(0,0,0,0.8)",
};

const MetricsChart: React.FC<MetricsChartProps> = ({
  type,
  data,
  lines,
  xKey = "time",
  title,
  yLabel,
  height = 240,
}) => {
  const seriesKeys =
    lines ??
    (data.length > 0
      ? Object.keys(data[0])
          .filter((k) => k !== xKey)
          .map((k, i) => ({
            key: k,
            color: COLORS[i % COLORS.length],
            label: undefined as string | undefined,
          }))
      : []);

  return (
    <div className="glass rounded-2xl p-5">
      {title && (
        <h3 className="text-sm font-semibold text-slate-200 mb-4">{title}</h3>
      )}
      <ResponsiveContainer width="100%" height={height}>
        {type === "line" ? (
          <LineChart data={data} margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis
              dataKey={xKey}
              tick={{ fontSize: 11, fill: "#64748b" }}
              stroke="rgba(255,255,255,0.08)"
            />
            <YAxis
              tick={{ fontSize: 11, fill: "#64748b" }}
              stroke="rgba(255,255,255,0.08)"
              label={
                yLabel
                  ? {
                      value: yLabel,
                      angle: -90,
                      position: "insideLeft",
                      fontSize: 11,
                      fill: "#64748b",
                    }
                  : undefined
              }
            />
            <Tooltip contentStyle={tooltipStyle} cursor={{ stroke: "rgba(255,255,255,0.1)" }} />
            <Legend wrapperStyle={{ fontSize: 12, color: "#94a3b8" }} />
            {seriesKeys.map(({ key, color, label }) => (
              <Line
                key={key}
                type="monotone"
                dataKey={key}
                name={label ?? key}
                stroke={color}
                strokeWidth={2.5}
                dot={false}
                activeDot={{ r: 4 }}
              />
            ))}
          </LineChart>
        ) : (
          <BarChart data={data} margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis
              dataKey={xKey}
              tick={{ fontSize: 11, fill: "#64748b" }}
              stroke="rgba(255,255,255,0.08)"
            />
            <YAxis
              tick={{ fontSize: 11, fill: "#64748b" }}
              stroke="rgba(255,255,255,0.08)"
            />
            <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(255,255,255,0.03)" }} />
            <Legend wrapperStyle={{ fontSize: 12, color: "#94a3b8" }} />
            {seriesKeys.map(({ key, color, label }) => (
              <Bar
                key={key}
                dataKey={key}
                name={label ?? key}
                fill={color}
                radius={[6, 6, 0, 0]}
                maxBarSize={80}
              />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
};

export default MetricsChart;
