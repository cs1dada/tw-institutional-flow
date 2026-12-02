<script setup lang="ts">
/**
 * 持倉成本分布圖。
 *
 * 左側：收盤價與合計持倉均價，兩線之間依帳上損益著色 (股價高於成本為紅、低於成本為綠)。
 * 右側：觀察期間 ETF 買進金額依價位分組的橫條圖，與左側共用同一個價格刻度，
 *       落在成本區間 (各家買進均價的 25% 到 75% 分位) 內的價位以強調色標示。
 *
 * 各 ETF 的成本線預設不畫，只有使用者點選的那一檔才顯示，避免十幾條線擠在一起。
 */
import { computed } from "vue"
import VChart from "vue-echarts"

import type { EtfCostDetail } from "@/types"
import { YI, formatDate } from "@/utils/format"
import { baseTooltip, buyColor, colors, sellColor } from "@/utils/theme"

const props = defineProps<{
    detail: EtfCostDetail
    /** 要顯示成本線的 ETF，null 表示不顯示 */
    highlight: string | null
}>()

// 右側價位分組的數量
const BIN_COUNT = 28
const PROFILE_SERIES = "買進金額分布"

function price(value: number | null | undefined): string {
    return value === null || value === undefined ? "--" : value.toLocaleString(undefined, { maximumFractionDigits: 2 })
}

function isNum(value: number | null | undefined): value is number {
    return value !== null && value !== undefined && Number.isFinite(value)
}

const option = computed(() => {
    const c = colors()
    const d = props.detail
    const labels = d.dates.map((date) => formatDate(date).slice(5))
    const buys = d.trades.filter((t) => t[2] > 0)
    const band = d.consensus?.band ?? null
    const highlightLine = props.highlight ? d.cost_lines[props.highlight] ?? null : null

    // 左右兩張圖要共用同一個價格範圍，價位分組才能對齊左側的刻度。
    // 範圍一律納入所有 ETF 的成本線，切換顯示哪一檔時刻度與右側分組才不會跟著變動
    const values: number[] = [
        ...d.close.filter(isNum),
        ...d.overall_cost.filter(isNum),
        ...buys.map((t) => t[3]),
        ...Object.values(d.cost_lines).flatMap((line) => line.filter(isNum)),
    ]
    if (band) {
        values.push(band[0], band[1])
    }
    const rawMin = Math.min(...values)
    const rawMax = Math.max(...values)
    const pad = (rawMax - rawMin) * 0.04 || rawMax * 0.02 || 1
    const yMin = rawMin - pad
    const yMax = rawMax + pad
    const step = (yMax - yMin) / BIN_COUNT

    const bins = Array.from({ length: BIN_COUNT }, (_, i) => ({ low: yMin + step * i, high: yMin + step * (i + 1), amount: 0 }))
    for (const [, , shares, p] of buys) {
        const i = Math.min(BIN_COUNT - 1, Math.max(0, Math.floor((p - yMin) / step)))
        bins[i].amount += shares * p
    }
    const inBand = (bin: { low: number; high: number }) => band !== null && bin.high >= band[0] && bin.low <= band[1]

    // 收盤價與合計持倉均價之間的損益色帶：以兩者較低者為底，再疊上差額
    const base = d.close.map((close, i) => {
        const cost = d.overall_cost[i]
        return isNum(close) && isNum(cost) ? Math.min(close, cost) : null
    })
    const gain = d.close.map((close, i) => {
        const cost = d.overall_cost[i]
        return isNum(close) && isNum(cost) ? Math.max(0, close - cost) : null
    })
    const loss = d.close.map((close, i) => {
        const cost = d.overall_cost[i]
        return isNum(close) && isNum(cost) ? Math.max(0, cost - close) : null
    })

    const meanLines: unknown[] = []
    if (d.consensus) {
        meanLines.push({
            yAxis: d.consensus.weighted,
            lineStyle: { color: c.trust, type: "dashed", width: 1 },
            label: { formatter: `加權均價 ${price(d.consensus.weighted)}`, color: c.secondary, position: "insideStartTop" },
        })
    }
    for (const event of d.events) {
        const i = d.dates.indexOf(event.date)
        if (i < 0) {
            continue
        }
        meanLines.push({
            xAxis: i,
            lineStyle: { color: c.muted, type: "dashed", width: 1 },
            label: { formatter: `除權 / 股本變動 ×${event.factor.toFixed(2)}`, color: c.secondary, position: "insideEndTop" },
        })
    }

    const valueAxis = {
        type: "value",
        min: yMin,
        max: yMax,
        axisLine: { show: false },
        axisTick: { show: false },
        splitLine: { lineStyle: { color: c.border, type: "dashed" } },
    }

    return {
        grid: [
            { left: 64, right: "26%", top: 44, bottom: 34 },
            { left: "76%", right: 16, top: 44, bottom: 34 },
        ],
        legend: {
            data: ["收盤價", "合計持倉均價", ...(props.highlight ? [`${props.highlight} 成本`] : []), PROFILE_SERIES],
            top: 0,
            icon: "roundRect",
            itemWidth: 10,
            itemHeight: 10,
            itemGap: 18,
            textStyle: { color: c.secondary, fontSize: 12 },
        },
        tooltip: {
            ...baseTooltip(),
            trigger: "axis",
            axisPointer: { type: "line", lineStyle: { color: c.muted } },
            formatter: (params: any[]) => {
                const first = params[0]
                if (!first) {
                    return ""
                }
                if (first.seriesName === PROFILE_SERIES) {
                    const bin = bins[first.dataIndex]
                    return `<strong>${price(bin.low)} ~ ${price(bin.high)} 元</strong><br>`
                        + `期間買進　${(bin.amount / YI).toFixed(2)} 億`
                        + (inBand(bin) ? `<br><span style="color:${c.muted}">位於成本區間內</span>` : "")
                }
                const i = first.dataIndex
                const close = d.close[i]
                const cost = d.overall_cost[i]
                const rows = [`<strong>${d.code} ${d.name ?? ""}　${formatDate(d.dates[i])}</strong>`]
                rows.push(`收盤價　${price(close)}`)
                rows.push(`合計持倉均價　${price(cost)}`)
                if (isNum(close) && isNum(cost) && cost > 0) {
                    const diff = ((close - cost) / cost) * 100
                    rows.push(`帳上損益　${diff >= 0 ? "+" : ""}${diff.toFixed(1)}%`)
                }
                if (highlightLine) {
                    rows.push(`${props.highlight} 成本　${price(highlightLine[i])}`)
                }
                const trades = d.trades.filter((t) => t[0] === d.dates[i])
                if (trades.length) {
                    rows.push(`<span style="color:${c.muted}">當日 ETF 買賣 (股數 × 推估價)</span>`)
                    for (const [, etf, shares, p] of trades) {
                        const lots = (shares / 1000).toLocaleString(undefined, { maximumFractionDigits: 0 })
                        rows.push(`${etf}　${shares > 0 ? "+" : ""}${lots} 張 @ ${price(p)}　${((shares * p) / YI).toFixed(2)} 億`)
                    }
                }
                return rows.join("<br>")
            },
        },
        xAxis: [
            {
                type: "category",
                gridIndex: 0,
                data: labels,
                boundaryGap: false,
                axisLine: { lineStyle: { color: c.border } },
                axisTick: { show: false },
                axisLabel: { color: c.muted, fontSize: 11 },
            },
            {
                type: "value",
                gridIndex: 1,
                name: "億",
                nameTextStyle: { color: c.muted, fontSize: 11 },
                axisLine: { show: false },
                axisTick: { show: false },
                splitLine: { show: false },
                axisLabel: { color: c.muted, fontSize: 11, formatter: (v: number) => (v / YI).toFixed(0) },
            },
        ],
        yAxis: [
            {
                ...valueAxis,
                gridIndex: 0,
                name: "元",
                nameTextStyle: { color: c.muted, fontSize: 11 },
                // 範圍上下緣是算出來的非整數，不顯示，只留中間的整齊刻度
                axisLabel: {
                    color: c.muted,
                    fontSize: 11,
                    showMinLabel: false,
                    showMaxLabel: false,
                    formatter: (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 0 }),
                },
            },
            // 右側用類別軸放價位分組；分組平均切分同一個價格範圍，因此與左側刻度對齊
            {
                type: "category",
                gridIndex: 1,
                data: bins.map((b) => price((b.low + b.high) / 2)),
                axisLine: { show: false },
                axisTick: { show: false },
                axisLabel: { show: false },
            },
        ],
        series: [
            {
                name: "損益底",
                type: "line",
                data: base,
                stack: "pnl",
                symbol: "none",
                lineStyle: { opacity: 0 },
                silent: true,
                tooltip: { show: false },
            },
            {
                name: "帳上獲利",
                type: "line",
                data: gain,
                stack: "pnl",
                symbol: "none",
                lineStyle: { opacity: 0 },
                areaStyle: { color: buyColor(), opacity: 0.14 },
                silent: true,
            },
            {
                name: "帳上虧損",
                type: "line",
                data: loss,
                stack: "pnl",
                symbol: "none",
                lineStyle: { opacity: 0 },
                areaStyle: { color: sellColor(), opacity: 0.18 },
                silent: true,
            },
            {
                name: "合計持倉均價",
                type: "line",
                data: d.overall_cost,
                symbol: "none",
                z: 3,
                lineStyle: { width: 2, color: c.foreign },
                itemStyle: { color: c.foreign },
                markLine: meanLines.length ? { silent: true, symbol: "none", data: meanLines } : undefined,
            },
            ...(highlightLine
                ? [{
                    name: `${props.highlight} 成本`,
                    type: "line",
                    data: highlightLine,
                    symbol: "none",
                    z: 4,
                    lineStyle: { width: 1.5, type: "dashed", color: c.trust },
                    itemStyle: { color: c.trust },
                }]
                : []),
            {
                name: "收盤價",
                type: "line",
                data: d.close,
                symbol: "circle",
                symbolSize: 6,
                showSymbol: false,
                z: 5,
                lineStyle: { width: 2, color: c.text },
                itemStyle: { color: c.text, borderColor: c.surface, borderWidth: 2 },
            },
            {
                name: PROFILE_SERIES,
                type: "bar",
                xAxisIndex: 1,
                yAxisIndex: 1,
                barCategoryGap: "18%",
                data: bins.map((bin) => ({
                    value: bin.amount,
                    itemStyle: {
                        color: inBand(bin) ? c.trust : c.muted,
                        opacity: inBand(bin) ? 0.85 : 0.4,
                        borderRadius: [0, 2, 2, 0],
                    },
                })),
                itemStyle: { color: c.trust },
            },
        ],
    }
})
</script>

<template>
    <VChart class="chart chart-tall" :option="option" autoresize />
</template>
