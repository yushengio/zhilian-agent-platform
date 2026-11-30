import ReactEChartsCore from 'echarts-for-react/lib/core';
import * as echarts from 'echarts/core';
import { PieChart as EChartsPie } from 'echarts/charts';
import { LegendComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';

echarts.use([EChartsPie, LegendComponent, TooltipComponent, CanvasRenderer]);
interface Props {
  data: Array<{ name: string; value: number }>;
  height?: number;
}
export default function PieChart({ data, height = 280 }: Props) {
  if (!data.length)
    return (
      <div className="flex items-center justify-center text-muted-foreground" style={{ height }}>
        暂无数据
      </div>
    );
  const option = {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0 },
    series: [{ type: 'pie', radius: ['42%', '72%'], data, label: { formatter: '{b}: {d}%' } }],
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
