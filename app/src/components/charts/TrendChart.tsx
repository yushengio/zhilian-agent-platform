import ReactEChartsCore from 'echarts-for-react/lib/core';
import * as echarts from 'echarts/core';
import { LineChart, BarChart } from 'echarts/charts';
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';

echarts.use([
  LineChart,
  BarChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer,
]);

export interface TrendSeries {
  name: string;
  key: string;
  type?: 'line' | 'bar';
  yAxisIndex?: number;
  stack?: string;
}
interface Props {
  data: Array<{ date: string } & Record<string, string | number>>;
  series: TrendSeries[];
  height?: number;
  emptyText?: string;
}

export default function TrendChart({ data, series, height = 300, emptyText = '暂无数据' }: Props) {
  if (!data.length)
    return (
      <div className="flex items-center justify-center text-muted-foreground" style={{ height }}>
        {emptyText}
      </div>
    );
  const styles = getComputedStyle(document.documentElement);
  const mutedForeground = styles.getPropertyValue('--muted-foreground').trim();
  const textColor = mutedForeground ? `hsl(${mutedForeground})` : '#888';
  const colors = ['--chart-1', '--chart-2', '--chart-3', '--chart-4', '--chart-5'].map(
    (name, index) =>
      styles.getPropertyValue(name).trim() ||
      ['#2563eb', '#16a34a', '#f59e0b', '#8b5cf6', '#ef4444'][index],
  );
  const option = {
    color: colors,
    tooltip: { trigger: 'axis' },
    legend: { textStyle: { color: textColor } },
    grid: {
      left: 48,
      right: series.some((item) => item.yAxisIndex === 1) ? 50 : 24,
      top: 36,
      bottom: 32,
      containLabel: true,
    },
    xAxis: {
      type: 'category',
      data: data.map((item) => item.date),
      axisLabel: { color: textColor },
    },
    yAxis: [0, 1]
      .slice(0, series.some((item) => item.yAxisIndex === 1) ? 2 : 1)
      .map((_, index) => ({
        type: 'value',
        axisLabel: { color: textColor },
        splitLine: { lineStyle: { color: 'rgba(128,128,128,.15)' } },
        position: index ? 'right' : 'left',
      })),
    series: series.map((item) => ({
      name: item.name,
      type: item.type || 'line',
      data: data.map((row) => row[item.key]),
      yAxisIndex: item.yAxisIndex || 0,
      stack: item.stack,
      smooth: item.type !== 'bar',
      showSymbol: false,
      ...(item.type === 'bar' ? { barMaxWidth: 32 } : {}),
    })),
  };
  return (
    <ReactEChartsCore
      echarts={echarts}
      option={option}
      style={{ height, width: '100%' }}
      notMerge
      lazyUpdate
    />
  );
}
