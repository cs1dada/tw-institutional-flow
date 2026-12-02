<script setup lang="ts">
/**
 * 主動式 ETF 的外框頁：頂端分頁列切換動向、當日進出、日報、累積趨勢四個子頁。
 *
 * 子頁各自有路由 (/etf/overview 等)，可以加書籤、重新整理也停在同一頁。
 * 用 keep-alive 保留子頁狀態，切回來時篩選條件與已載入的資料都還在，不必重新抓取。
 */
interface HubTab {
    to: string
    label: string
}

const TABS: HubTab[] = [
    { to: "/etf/overview", label: "動向" },
    { to: "/etf/daily", label: "當日進出" },
    { to: "/etf/reports", label: "日報" },
    { to: "/etf/trend", label: "累積趨勢" },
]
</script>

<template>
    <div class="etf-hub">
        <nav class="hub-tabs" aria-label="主動式 ETF 分頁">
            <div class="hub-track">
                <RouterLink
                    v-for="tab in TABS"
                    :key="tab.to"
                    :to="tab.to"
                    class="hub-tab"
                    active-class="is-active"
                >
                    {{ tab.label }}
                </RouterLink>
            </div>
        </nav>
        <RouterView v-slot="{ Component }">
            <KeepAlive>
                <component :is="Component" />
            </KeepAlive>
        </RouterView>
    </div>
</template>

<style scoped>
/*
 * 分頁列固定在視窗頂端：點側邊欄的區塊捷徑捲到頁面中段後，
 * 不必捲回最上面也能切換分頁。要有底色，捲動時下方內容才不會透出來
 */
.hub-tabs {
    position: sticky;
    top: 0;
    z-index: 10;
    margin: 0 0 14px;
    padding: 4px 0;
    /* 頁面實際底色是白色 (body 的 --surface-0 定義在 .viz-root 內，取不到)，這裡要一致才不會出現色帶 */
    background: #fff;
    /* 窄螢幕放不下時改為左右滑動，不換行 */
    overflow-x: auto;
    scrollbar-width: none;
}

.hub-tabs::-webkit-scrollbar {
    display: none;
}

/*
 * 分段控制項：四個分頁放在同一條灰色軌道裡，目前所在的分頁浮起成白色方塊。
 * 比只有底線的文字更像「可以切換的選項」，圓角與外框沿用頁面卡片的樣式
 */
.hub-track {
    display: inline-flex;
    gap: 2px;
    padding: 2px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: #ebeae6;
}

.hub-tab {
    flex: none;
    min-width: 88px;
    padding: 3px 18px;
    border-radius: 6px;
    color: var(--text-secondary);
    font-size: 14px;
    text-align: center;
    text-decoration: none;
    white-space: nowrap;
    transition: background-color 0.15s, color 0.15s;
}

.hub-tab:hover {
    background: rgba(255, 255, 255, 0.55);
    color: var(--text-primary);
}

.hub-tab.is-active {
    background: var(--surface-1);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12);
    color: var(--text-primary);
    font-weight: 600;
}

/* 側邊欄捷徑捲到區塊時，預留分頁列的高度，區塊標題才不會被蓋住 */
.etf-hub :deep(section[data-nav]) {
    scroll-margin-top: 52px;
}

@media (max-width: 900px) {
    .hub-tab {
        min-width: 0;
        padding: 3px 12px;
    }
}
</style>
