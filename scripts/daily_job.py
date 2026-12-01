"""每日排程進入點。

執行內容：
1. 個股主檔超過 7 天未更新時重新抓取 (新上市、產業重分類)
2. 匯入今日資料
3. 抓取主動式 ETF 最新一日的持股 (過去的日期用 backfill_etf.py 回補)，
   並匯入本機代抓的持股檔案 (見 sync_manual_etf.py)
4. 更新大盤指數日線 (證交所以月為單位提供，重抓最近兩個月即可)
5. 補抓近 7 天內資料不齊全的工作日
   (上市約 16:00 才公布，排程跑得早會只拿到上櫃或整天沒有資料)
6. 清除已不再追蹤的 ETF 持股 (例如停抓的海外 ETF)
7. 抓取題材股的年度 EPS 共識 (Yahoo Finance，估值趨勢矩陣用)，失敗時只記錄、不中斷排程
8. 大盤籌碼與總體指標：櫃買指數、三大法人金額、融資融券與維持率、匯率與 VIX，
   以及流動性觀察的美元指數與美債 2Y、10Y 殖利率。
   籌碼的歷史每次只補一部分，失敗時只記錄、不中斷排程
9. 集保股權分散表 (每週一份，開放資料只有最新一週)，並匯入 data/holders_manual/ 的補查資料。
   每天都檢查，已匯入的週次會略過；失敗時只記錄、不中斷排程
10. 期交所盤後資料：期貨每日行情 (含全市場未沖銷契約數) 與三大法人期貨未平倉。
    資料表是空的會自動回補一年；失敗時只記錄、不中斷排程

用法：
    python scripts/daily_job.py
"""
import logging
import time
from datetime import date, datetime, timedelta

import _bootstrap

_bootstrap.setup_logging()

from app import config
from app.db import connect, init_schema
from app.fetchers.etf import supported_etfs
from app.services.etf_ingest import ingest_etf_holdings
from app.services.etf_manual import import_manual
from app.services import holders
from app.services.index_ingest import ingest_index_months
from app.services.credit_ingest import ingest_credit
from app.services.market_ingest import ingest_liquidity, ingest_macro, ingest_pending_chip, ingest_tpex_index
from app.services.futures_ingest import ingest_future_daily, ingest_future_inst
from app.services.ingest import ingest_date, update_stock_info
from app.services.valuation import ingest_eps_estimates

logger = logging.getLogger(__name__)

STOCK_INFO_MAX_AGE_DAYS = 7
RECHECK_DAYS = 7
# 指數重抓的月數，涵蓋跨月時尚未收齊的上個月
INDEX_MONTHS = 2
# 指數尚無任何資料時的回補月數，月線才有足夠的 K 棒
INDEX_BACKFILL_MONTHS = 120


def refresh_stock_info_if_stale(conn):
    """個股主檔過期時重新抓取。

    以最近一次更新時間 (MAX) 判斷，不可用 MIN：已下市或到期的標的不會再出現在
    ISIN 清單中，它們的 updated_at 永遠停在舊日期，用 MIN 會讓每次排程都判定過期、
    重抓整份主檔 (ISIN 網站從 GitHub 連線時常要十幾分鐘，曾因此超過 job 時限)。
    """
    row = conn.execute("SELECT MAX(updated_at) FROM stock_info").fetchone()
    if row and row[0]:
        updated = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
        if datetime.now() - updated < timedelta(days=STOCK_INFO_MAX_AGE_DAYS):
            print(f"個股主檔於 {row[0]} 更新，仍在有效期內")
            return
    print("個股主檔已過期，重新抓取")
    update_stock_info(conn=conn)


def find_incomplete_dates(conn):
    """找出近期資料不齊全、需要重抓的工作日。

    包含三種情況：
    - 只收錄到單一市場 (上市約 16:00 才公布，排程跑得早會只拿到上櫃)
    - 兩個市場都沒有資料，且只在當天抓過 (可能是當天太早抓、尚未公布)
    - 完全沒有抓取紀錄 (排程當天沒有執行)

    兩個市場都沒有資料、但隔天之後重抓仍查無資料的日期，視為休市日不再重抓，
    避免連假期間每天重複查詢。
    """
    today = date.today()
    since = (today - timedelta(days=RECHECK_DAYS)).strftime("%Y%m%d")
    rows = conn.execute(
        """
        SELECT date,
               SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END) AS ok_markets,
               MAX(REPLACE(SUBSTR(updated_at, 1, 10), '-', '')) AS last_fetched
        FROM ingest_log
        WHERE date >= ?
        GROUP BY date
        """,
        (since,),
    ).fetchall()
    logs = {row["date"]: row for row in rows}

    pending = []
    for offset in range(RECHECK_DAYS, 0, -1):
        day = today - timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        date_str = day.strftime("%Y%m%d")
        log = logs.get(date_str)
        if log is None:
            pending.append(date_str)
        elif log["ok_markets"] >= 2:
            continue
        elif log["ok_markets"] == 1 or log["last_fetched"] <= date_str:
            pending.append(date_str)
    return pending


def index_months(conn):
    """指數還沒有任何資料時一次回補多年，之後每天只重抓最近兩個月。"""
    row = conn.execute("SELECT COUNT(*) FROM index_daily").fetchone()
    if row and row[0]:
        return INDEX_MONTHS
    print(f"大盤指數尚無資料，回補最近 {INDEX_BACKFILL_MONTHS} 個月")
    return INDEX_BACKFILL_MONTHS


def purge_untracked_etfs(conn):
    """刪除不在 ETF_ISSUER 內的 ETF 持股與快照，停抓的 ETF 才不會留在頁面上。"""
    codes = supported_etfs()
    marks = ",".join("?" * len(codes))
    removed = {}
    for table in ("etf_holding", "etf_snapshot"):
        cur = conn.execute(f"DELETE FROM {table} WHERE etf_code NOT IN ({marks})", codes)
        if cur.rowcount:
            removed[table] = cur.rowcount
    conn.commit()
    if removed:
        print("清除不再追蹤的 ETF：" + "、".join(f"{t} {n} 筆" for t, n in removed.items()))


def update_eps_estimates(conn):
    """EPS 共識來自非官方介面，可能限流或改版，失敗時頁面沿用前一次的值。"""
    try:
        stats = ingest_eps_estimates(conn)
    except Exception:
        logger.exception("題材股 EPS 共識抓取失敗")
        return
    print(f"題材股 EPS 共識 {stats['saved']} / {stats['total']} 檔")
    if stats["no_analysts"]:
        print(f"  沒有分析師人數：{stats['no_analysts']} 檔")
    if stats["errors"]:
        print(f"  抓取失敗：{' '.join(stats['errors'])}")


def update_market(conn, today):
    """大盤頁的籌碼與總體指標。來源眾多，任一項失敗都不影響主要資料的匯出。"""
    try:
        print(f"櫃買指數更新 {ingest_tpex_index(conn)} 個交易日")
    except Exception:
        logger.exception("櫃買指數抓取失敗")
    try:
        counts = ingest_macro(conn)
        print("總體指標：" + "、".join(f"{k} {v} 筆" for k, v in counts.items()))
    except Exception:
        logger.exception("總體指標抓取失敗")
    try:
        counts = ingest_liquidity(conn)
        print("流動性觀察：" + "、".join(f"{k} {v} 筆" for k, v in counts.items()))
    except Exception:
        logger.exception("流動性觀察資料抓取失敗")
    try:
        # 今天若是交易日，加權指數已在前面寫入，會出現在交易日曆裡；
        # 另外明確帶入今天，指數尚未公布時也能先抓法人
        extra = [today] if date.today().weekday() < 5 else []
        dates = ingest_pending_chip(conn=conn, extra_dates=extra)
        print(f"大盤籌碼抓取 {len(dates)} 個交易日")
    except Exception:
        logger.exception("大盤籌碼抓取失敗")
    # 臺股儀表板的官方維持率、追繳處分與槓桿指標，各來源的失敗已在內部處理
    counts = ingest_credit(conn)
    print("信用交易指標：" + "、".join(
        f"{k} {'失敗' if v is None else f'{v} 筆'}" for k, v in counts.items()
    ))


def update_futures(conn):
    """期交所盤後資料，兩項各自獨立，任一項失敗都不影響另一項。"""
    for label, ingest in (("期貨每日行情", ingest_future_daily), ("法人期貨未平倉", ingest_future_inst)):
        try:
            counts = ingest(conn)
            print(f"{label}：" + "、".join(f"{k} {v} 個交易日" for k, v in counts.items()))
        except Exception:
            logger.exception("%s抓取失敗", label)


def update_holders(conn):
    """集保股權分散：沒抓到的週次之後無法回補，但不影響其他資料，失敗時只記錄。"""
    try:
        for week, count in holders.ingest_latest(conn).items():
            print(f"集保股權分散 {week}：{f'匯入 {count} 檔' if count else '已匯入過'}")
    except Exception:
        logger.exception("集保股權分散抓取失敗")
    try:
        for week, count in holders.import_manual(conn).items():
            print(f"集保股權分散 {week}：匯入補查資料 {count} 檔")
    except Exception:
        logger.exception("集保股權分散補查資料匯入失敗")


def main():
    init_schema()
    conn = connect()
    try:
        refresh_stock_info_if_stale(conn)

        today = date.today().strftime("%Y%m%d")
        # 盤中或證交所尚未公布時，查詢當日會回傳錯誤頁面，不可中斷後續的補抓與匯出
        try:
            count = ingest_date(today, conn=conn)
            print(f"{today} 匯入 {count} 筆")
        except Exception:
            logger.exception("%s 當日資料抓取失敗，留待下次排程補抓", today)

        # 主動式 ETF 持股只有當日快照，必須每天抓才能累積出變動
        etf_results = ingest_etf_holdings(conn=conn)
        etf_ok = [r for r in etf_results if r["status"] == "ok"]
        print(f"ETF 持股完成 {len(etf_ok)} / {len(etf_results)} 檔")
        for r in etf_results:
            if r["status"] != "ok":
                print(f"  {r['etf_code']} {r['status']} {r.get('message', '')}")

        # 封鎖海外 IP 的投信改由本機代抓，這裡匯入資料庫還沒有的日期
        for code, count in import_manual(conn).items():
            print(f"{code} 匯入本機代抓持股 {count} 天")

        index_rows = ingest_index_months(index_months(conn), conn=conn)
        print(f"大盤指數更新 {index_rows} 個交易日")

        pending = [d for d in find_incomplete_dates(conn) if d != today]
        for date_str in pending:
            time.sleep(config.THROTTLE_SECONDS)
            count = ingest_date(date_str, conn=conn)
            print(f"補抓 {date_str}，共 {count} 筆")
        if not pending:
            print("近期無資料不齊全的日期")

        purge_untracked_etfs(conn)
        update_eps_estimates(conn)
        update_market(conn, today)
        update_futures(conn)
        update_holders(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
