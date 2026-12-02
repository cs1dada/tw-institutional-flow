/**
 * ECharts 按需引入。
 *
 * vue-echarts 7 不會自動註冊圖表與元件，必須在這裡 use 過才畫得出來。
 * 舊版載入的是 1007 KB 的完整版，這裡只引入實際用到的圖表，
 * 打包後的體積小很多，對 PWA 的首次載入有感。
 */
import {
    BarChart,
    CandlestickChart,
    HeatmapChart,
    LineChart,
    SankeyChart,
    ScatterChart,
    TreemapChart,
} from "echarts/charts"
import {
    AxisPointerComponent,
    DataZoomComponent,
    GridComponent,
    LegendComponent,
    MarkAreaComponent,
    MarkLineComponent,
    MarkPointComponent,
    TitleComponent,
    TooltipComponent,
    VisualMapPiecewiseComponent,
} from "echarts/components"
import { use } from "echarts/core"
import { CanvasRenderer } from "echarts/renderers"

use([
    CanvasRenderer,
    // 圖表類型：K 線、均線、長條、類股資金分布、ETF 買進紀錄
    CandlestickChart,
    LineChart,
    BarChart,
    TreemapChart,
    ScatterChart,
    SankeyChart,
    // 題材輪動熱力圖 (籌碼分布)
    HeatmapChart,
    // 座標軸、提示框、圖例與縮放
    GridComponent,
    TooltipComponent,
    LegendComponent,
    DataZoomComponent,
    AxisPointerComponent,
    // 成本區間與參考線
    MarkAreaComponent,
    MarkLineComponent,
    // 題材趨勢線的峰值標記
    MarkPointComponent,
    // 多格圖表各自的標題 (大盤籌碼圖)
    TitleComponent,
    // 依數值分段上色的線 (維持率與 VIX 的分區)，也用於熱力圖的分段色階
    VisualMapPiecewiseComponent,
])
