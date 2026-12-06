"""分析师预期类因子的公共计算工具（CAFR/AFR/PAFR/预期惯性/异常覆盖/改进评级/盈利修正/综合）。

本模块只使用 ``BaseData`` 暴露的接口，不读取任何框架源码或原始 parquet。
所有面板函数的约定：
    panel[di] 表示“第 di 天可用的因子值”，即只使用了 di-1 及更早的数据；
    panel[0] 恒为 NaN（没有历史数据）。
矩阵形状均为 (n_days, n_stocks)，行列与 ``base.dates`` / ``base.codes`` 对齐。

数据口径调整（详见各因子文件）：
1. 本地样本 2019-11-01 ~ 2023-12-29，无法像研报一样回看完整 3 年做分析师能力
   筛选；改进评级在历史不足 3 年时使用“至少 1 年、最多 3 年”的扩展窗口。
2. 研报中的行业、机构持仓比例、PE/PB、ROE 等协变量/异象指标不在
   ``data_interface.md`` 可用字段内，相关因子只用可得变量近似，并在对应
   ``.py`` 文件顶部注明。
"""

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

def cs_percentile_rank(x):
    """一维横截面百分位排名，返回 (0, 1) 区间，NaN 原样保留。"""
    out = np.full(x.shape, np.nan, dtype=float)
    mask = np.isfinite(x)
    n = int(mask.sum())
    if n == 0:
        return out
    vals = x[mask]
    ranks = np.argsort(np.argsort(vals, kind="mergesort"), kind="mergesort")
    out[mask] = (ranks + 0.5) / n
    return out


def nanmean_cols(mat):
    """按列求均值；整列全 NaN 时返回 NaN。"""
    cnt = np.sum(np.isfinite(mat), axis=0)
    total = np.nansum(mat, axis=0)
    out = np.full(mat.shape[1], np.nan, dtype=float)
    valid = cnt > 0
    out[valid] = total[valid] / cnt[valid]
    return out


def nanmean_axis0(stack):
    """沿第 0 轴求均值；全部为 NaN 的位置返回 NaN，且不触发空切片警告。"""
    cnt = np.sum(np.isfinite(stack), axis=0)
    total = np.nansum(stack, axis=0)
    out = np.full(stack.shape[1:], np.nan, dtype=float)
    valid = cnt > 0
    out[valid] = total[valid] / cnt[valid]
    return out


def _rankdata(x):
    """等价于 scipy.stats.rankdata 的平均秩实现（避免额外依赖 scipy）。"""
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=float)
    ranks[order] = np.arange(1, len(x) + 1, dtype=float)
    # 处理并列值：取平均秩
    sorted_x = x[order]
    i = 0
    while i < len(x):
        j = i + 1
        while j < len(x) and sorted_x[j] == sorted_x[i]:
            j += 1
        if j - i > 1:
            avg = (i + 1 + j) / 2.0
            ranks[order[i:j]] = avg
        i = j
    return ranks


def _spearman(x, y):
    """手工计算 Spearman 秩相关；样本不足或方差为 0 时返回 NaN。"""
    mask = np.isfinite(x) & np.isfinite(y)
    if mask.sum() < 8:
        return np.nan
    xr = _rankdata(x[mask])
    yr = _rankdata(y[mask])
    if np.std(xr) == 0 or np.std(yr) == 0:
        return np.nan
    return float(np.corrcoef(xr, yr)[0, 1])


def ols_residual(y, X):
    """带截距的横截面 OLS 残差。

    参数
    ----
    y : (n,) 因变量
    X : (n, k) 自变量（不含截距，函数内部自动加一列 1）
    返回 (n,) 残差；无法参与回归的样本保持 NaN。
    """
    y = np.asarray(y, dtype=float)
    X = np.asarray(X, dtype=float)
    if X.ndim == 1:
        X = X[:, None]
    out = np.full(y.shape, np.nan, dtype=float)
    mask = np.isfinite(y) & np.all(np.isfinite(X), axis=1)
    if mask.sum() <= X.shape[1] + 1:
        return out
    Xm = np.column_stack([np.ones(mask.sum()), X[mask]])
    beta, *_ = np.linalg.lstsq(Xm, y[mask], rcond=None)
    out[mask] = y[mask] - Xm @ beta
    return out


def _asof_index(sorted_dates, query_dates):
    """把 query_dates 映射到 sorted_dates 中“不晚于它的最后一个下标”。"""
    return np.searchsorted(sorted_dates, query_dates, side="right") - 1


# ---------------------------------------------------------------------------
# 行情 / 指数辅助
# ---------------------------------------------------------------------------

def index_close_aligned(base, code="000300"):
    """取指定指数收盘价，并对齐到股票面板的 self.dates（可能含少量 NaN）。"""
    idx = np.asarray(base.get_index_data("close"), dtype=float)
    cols = list(base.index_codes)
    j = cols.index(code)
    s = pd.Series(idx[:, j], index=pd.DatetimeIndex(base.index_dates))
    s = s.reindex(pd.DatetimeIndex(base.dates))
    return s.to_numpy(dtype=float)


def excess_momentum_panel(close, idx_close, window):
    """个股相对指数的区间超额动量：close_t/close_{t-window} - 1 - 指数同区间收益。"""
    n_days = close.shape[0]
    out = np.full(close.shape, np.nan, dtype=float)
    if n_days <= window:
        return out
    stock_ret = close[window:] / close[:-window] - 1.0
    idx_ret = idx_close[window:] / idx_close[:-window] - 1.0
    out[window:] = stock_ret - idx_ret[:, None]
    return out


# ---------------------------------------------------------------------------
# 盈利预测事件：AFR / PAFR / 盈利修正
# ---------------------------------------------------------------------------

def build_forecast_events(base, close, idx_close, report_momentum_days=60):
    """构建“分析师-股票-研报”级别的 FY2 盈利预测修正事件表。

    返回 DataFrame，字段包括：
        date_idx, code_idx, revision, high_innovation,
        between_mom, pre_mom
    其中 revision 已按研报口径缩尾到 [-0.25, 0.25]；
    between_mom 为同一分析师两次报告之间的个股超额收益；
    pre_mom 为报告发布前 report_momentum_days 个交易日的个股超额收益。
    """
    f = base.get_analyst_forecast_detail()
    f = f[f["is_fy2"]].copy()
    f = f[f["fore_profit"].notna()].copy()

    dates = pd.DatetimeIndex(base.dates)
    n_days = len(dates)
    n_stocks = len(base.codes)
    code_to_idx = {c: i for i, c in enumerate(base.codes)}

    # 发布日 -> 交易日下标（不晚于发布日的最后一个交易日）
    f["date_idx"] = _asof_index(dates.values, f["publish_date"].values)
    f = f[(f["date_idx"] >= 0) & (f["date_idx"] < n_days)].copy()
    f["code_idx"] = f["code"].map(code_to_idx)
    f = f[f["code_idx"].notna()].copy()
    f["code_idx"] = f["code_idx"].astype(int)

    # 同一 (股票, 作者) 按时间排序，取上一次预测
    f = f.sort_values(["code", "author", "publish_date", "report_id"]).reset_index(drop=True)
    grp = f.groupby(["code", "author"], sort=False)
    f["prev_profit"] = grp["fore_profit"].shift(1)
    f["prev_date_idx"] = grp["date_idx"].shift(1)

    # 修正幅度 = (本次 - 上次) / |上次|；同日两份报告不算“上一次”
    f["revision_raw"] = (f["fore_profit"] - f["prev_profit"]) / np.abs(f["prev_profit"])
    same_day = f["prev_date_idx"] == f["date_idx"]
    f.loc[same_day, "revision_raw"] = np.nan
    f.loc[~np.isfinite(f["revision_raw"]), "revision_raw"] = np.nan
    f["revision"] = f["revision_raw"].clip(-0.25, 0.25)

    # 高创新性修正：本次预测同时高于（或同时低于）上次预测与一致预期
    consensus = np.asarray(base.get_consensus_data("con_profit_fy12"), dtype=float)
    f["consensus"] = consensus[f["date_idx"].to_numpy(), f["code_idx"].to_numpy()]
    both_valid = f["prev_profit"].notna() & f["consensus"].notna() & (~same_day)
    above = (f["fore_profit"] > f["prev_profit"]) & (f["fore_profit"] > f["consensus"])
    below = (f["fore_profit"] < f["prev_profit"]) & (f["fore_profit"] < f["consensus"])
    f["high_innovation"] = np.where(both_valid, (above | below).astype(float), np.nan)

    # 事件级动量：两次报告之间 / 报告发布前
    cur_i = f["date_idx"].to_numpy()
    prev_i = f["prev_date_idx"].to_numpy()
    code_i = f["code_idx"].to_numpy()

    between = np.full(len(f), np.nan, dtype=float)
    valid_prev = np.isfinite(prev_i) & (prev_i >= 0)
    p = prev_i[valid_prev].astype(int)
    c = cur_i[valid_prev]
    if len(p):
        stock_ret = close[c, code_i[valid_prev]] / close[p, code_i[valid_prev]] - 1.0
        idx_ret = idx_close[c] / idx_close[p] - 1.0
        between[valid_prev] = stock_ret - idx_ret
    f["between_mom"] = between

    pre = np.full(len(f), np.nan, dtype=float)
    valid_pre = cur_i >= report_momentum_days
    c2 = cur_i[valid_pre]
    if len(c2):
        stock_ret = close[c2, code_i[valid_pre]] / close[c2 - report_momentum_days, code_i[valid_pre]] - 1.0
        idx_ret = idx_close[c2] / idx_close[c2 - report_momentum_days] - 1.0
        pre[valid_pre] = stock_ret - idx_ret
    f["pre_mom"] = pre

    keep = ["date_idx", "code_idx", "revision", "high_innovation", "between_mom", "pre_mom"]
    return f[keep].sort_values("date_idx").reset_index(drop=True)


def aggregate_forecast_panels(base, events, window_months=3, min_reports=3):
    """把事件表聚合为逐日面板（panel[di] 只用 di-1 及更早的事件）。

    返回 dict：
        afr / between_mom / pre_mom      —— AFR 与 PAFR 所需
        revmag / upratio / hirevmag / hiupratio / n_reports —— 盈利修正所需
    """
    dates = pd.DatetimeIndex(base.dates)
    n_days = len(dates)
    n_stocks = len(base.codes)

    ev_date = events["date_idx"].to_numpy()
    ev_code = events["code_idx"].to_numpy()
    revision = events["revision"].to_numpy(dtype=float)
    high = events["high_innovation"].to_numpy(dtype=float)
    between = events["between_mom"].to_numpy(dtype=float)
    pre = events["pre_mom"].to_numpy(dtype=float)

    # 3 个自然月前对应的交易日下标
    start_dates = dates - pd.DateOffset(months=window_months)
    start_idx = np.searchsorted(dates.values, start_dates.values, side="left")

    fields = ["afr", "between_mom", "pre_mom", "revmag",
              "upratio", "hirevmag", "hiupratio"]
    panels = {k: np.full((n_days, n_stocks), np.nan, dtype=float) for k in fields}
    n_reports = np.zeros((n_days, n_stocks), dtype=float)

    def _mean(vals, codes, mask):
        cnt = np.bincount(codes[mask], minlength=n_stocks).astype(float)
        s = np.bincount(codes[mask], weights=vals[mask], minlength=n_stocks)
        out = np.full(n_stocks, np.nan, dtype=float)
        ok = cnt > 0
        out[ok] = s[ok] / cnt[ok]
        return out, cnt

    # 只做 di=1..n_days-1；di=0 无历史。
    # 因子日 di 的截止日是 di-1，因此 3 个月窗口从 dates[di-1]-3m 开始。
    for di in range(1, n_days):
        lo = np.searchsorted(ev_date, start_idx[di - 1], side="left")
        hi = np.searchsorted(ev_date, di - 1, side="right")
        if hi <= lo:
            continue
        c = ev_code[lo:hi]
        rev = revision[lo:hi]
        hi_f = high[lo:hi]
        btw = between[lo:hi]
        pre_f = pre[lo:hi]

        cnt_all = np.bincount(c, minlength=n_stocks).astype(float)
        n_reports[di] = cnt_all

        rev_valid = np.isfinite(rev)
        rev_m, rev_cnt = _mean(rev, c, rev_valid)
        panels["revmag"][di] = rev_m

        # 上调占比：上调研报数 / 有效修正研报数
        up_cnt = np.bincount(c[rev_valid & (rev > 0)], minlength=n_stocks).astype(float)
        up_ratio = np.full(n_stocks, np.nan, dtype=float)
        ok = rev_cnt > 0
        up_ratio[ok] = up_cnt[ok] / rev_cnt[ok]
        panels["upratio"][di] = up_ratio

        # 高创新性修正幅度
        hi_valid = np.isfinite(hi_f)
        hi_rev_vals = np.where(hi_f > 0, rev, np.nan)  # 仅保留高创新性事件的修正
        hi_m, _ = _mean(hi_rev_vals, c, hi_valid & np.isfinite(hi_rev_vals))
        panels["hirevmag"][di] = hi_m

        # 高创新性上调占比（分母仍为有效修正研报数，与普通上调占比保持一致）
        hi_up_cnt = np.bincount(
            c[hi_valid & (hi_f > 0) & rev_valid & (rev > 0)], minlength=n_stocks
        ).astype(float)
        hi_up_ratio = np.full(n_stocks, np.nan, dtype=float)
        hi_up_ratio[ok] = hi_up_cnt[ok] / rev_cnt[ok]
        panels["hiupratio"][di] = hi_up_ratio

        # 事件均值：AFR / 两次报告间动量 / 报告前动量
        for name, vals in (("afr", rev), ("between_mom", btw), ("pre_mom", pre_f)):
            m, _ = _mean(vals, c, np.isfinite(vals))
            panels[name][di] = m

        # AFR 要求过去 3 个月至少 min_reports 篇研报
        if min_reports > 0:
            too_few = cnt_all < min_reports
            panels["afr"][di, too_few] = np.nan
            panels["between_mom"][di, too_few] = np.nan
            panels["pre_mom"][di, too_few] = np.nan
            panels["revmag"][di, too_few] = np.nan
            panels["upratio"][di, too_few] = np.nan
            panels["hirevmag"][di, too_few] = np.nan
            panels["hiupratio"][di, too_few] = np.nan

    panels["n_reports"] = n_reports
    return panels


def pafr_panel(base, close, idx_close, window_months=3, min_reports=3):
    """逐日 PAFR（真知灼见）面板：AFR 剔除动量后的横截面回归残差。

    回归自变量：
        between_mom —— 同一分析师两次报告之间的个股超额收益（事件均值）
        pre_mom     —— 报告发布前 60 个交易日的个股超额收益（事件均值）
        mom5        —— 因子使用前 5 个交易日的个股超额收益
        mom30       —— 因子使用前 30 个交易日的个股超额收益
    研报采用“依次回归取残差”，在多个动量变量同时放入一个多元回归时，
    残差同样与所有自变量正交，是等价的高维推广，故这里使用单次多元回归。
    """
    n_days, n_stocks = close.shape
    events = build_forecast_events(base, close, idx_close)
    agg = aggregate_forecast_panels(
        base, events, window_months=window_months, min_reports=min_reports
    )
    mom5 = excess_momentum_panel(close, idx_close, 5)
    mom30 = excess_momentum_panel(close, idx_close, 30)

    out = np.full((n_days, n_stocks), np.nan, dtype=float)
    for di in range(1, n_days):
        y = agg["afr"][di]
        t = di - 1
        X = np.column_stack([
            agg["between_mom"][di],
            agg["pre_mom"][di],
            mom5[t],
            mom30[t],
        ])
        out[di] = ols_residual(y, X)
    return out


# ---------------------------------------------------------------------------
# 分析师评级：改进评级
# ---------------------------------------------------------------------------

def build_rating_events(base, close, market_value, reversal_window=21):
    """构建评级事件表，并附带事件时点的小市值/反转异象排名。"""
    r = base.get_analyst_rating_detail()
    r = r[r["rating_score"].notna()].copy()

    dates = pd.DatetimeIndex(base.dates)
    n_days = len(dates)
    n_stocks = len(base.codes)
    code_to_idx = {c: i for i, c in enumerate(base.codes)}

    r["date_idx"] = _asof_index(dates.values, r["date"].values)
    r = r[(r["date_idx"] >= 0) & (r["date_idx"] < n_days)].copy()
    r["code_idx"] = r["code"].map(code_to_idx)
    r = r[r["code_idx"].notna()].copy()
    r["code_idx"] = r["code_idx"].astype(int)

    # 为避免使用评级发布日当天收盘，异象指标统一取发布日前一交易日
    lag_idx = np.clip(r["date_idx"].to_numpy() - 1, 0, n_days - 1)
    r["anom_idx"] = lag_idx

    # 小市值异象：-log(流通市值)，越大越偏小市值
    size_rank_panel = np.full((n_days, n_stocks), np.nan, dtype=float)
    rev_rank_panel = np.full((n_days, n_stocks), np.nan, dtype=float)
    for t in range(n_days):
        with np.errstate(invalid="ignore", divide="ignore"):
            mv = market_value[t]
            size_anom = np.where(mv > 0, -np.log(mv), np.nan)
        size_rank_panel[t] = cs_percentile_rank(size_anom)
        if t >= reversal_window:
            ret = close[t] / close[t - reversal_window] - 1.0
            rev_rank_panel[t] = cs_percentile_rank(-ret)

    r["size_rank"] = size_rank_panel[lag_idx, r["code_idx"].to_numpy()]
    r["rev_rank"] = rev_rank_panel[lag_idx, r["code_idx"].to_numpy()]

    authors = sorted(r["author"].unique())
    author_to_id = {a: i for i, a in enumerate(authors)}
    r["author_id"] = r["author"].map(author_to_id).astype(int)

    r = r.sort_values("date_idx").reset_index(drop=True)
    keep = ["date_idx", "code_idx", "author_id", "rating_score", "size_rank", "rev_rank"]
    return r[keep], len(authors)


def month_end_indices(dates):
    """每个自然月的最后一个交易日下标。"""
    idx = pd.Series(np.arange(len(dates)), index=pd.DatetimeIndex(dates))
    out = []
    for _, grp in idx.groupby([idx.index.year, idx.index.month]):
        out.append(int(grp.iloc[-1]))
    return np.array(sorted(out), dtype=int)


def rating_skill_snapshots(rating_events, n_authors, dates,
                           max_history_days=756, min_history_days=252,
                           min_events=10, select_frac=0.5):
    """逐月计算分析师“异象捕捉能力”并筛选前 50%。

    能力 = 分析师历史评级分数与可得异象指标（小市值、反转）的 Spearman 秩相关均值。
    因本地样本仅约 4 年，历史窗口取“至少 1 年、最多 3 年”。

    返回 (snapshot_days, selected_matrix)，selected_matrix[s, author_id] 为 bool。
    """
    snap_days = month_end_indices(dates)
    snap_days = snap_days[snap_days >= min_history_days]
    ev_date = rating_events["date_idx"].to_numpy()
    ev_author = rating_events["author_id"].to_numpy()
    ev_rating = rating_events["rating_score"].to_numpy(dtype=float)
    ev_size = rating_events["size_rank"].to_numpy(dtype=float)
    ev_rev = rating_events["rev_rank"].to_numpy(dtype=float)

    selected = np.zeros((len(snap_days), n_authors), dtype=bool)
    for si, day in enumerate(snap_days):
        lo = np.searchsorted(ev_date, max(0, day - max_history_days), side="left")
        hi = np.searchsorted(ev_date, day, side="right")
        if hi <= lo:
            continue
        a = ev_author[lo:hi]
        rt = ev_rating[lo:hi]
        sz = ev_size[lo:hi]
        rv = ev_rev[lo:hi]

        skill = np.full(n_authors, np.nan, dtype=float)
        # 只遍历该窗口内出现过的分析师，避免无谓循环
        for aid in np.unique(a):
            m = a == aid
            if m.sum() < min_events:
                continue
            cors = []
            if np.isfinite(sz[m]).sum() >= min_events:
                c1 = _spearman(rt[m], sz[m])
                if np.isfinite(c1):
                    cors.append(c1)
            if np.isfinite(rv[m]).sum() >= min_events:
                c2 = _spearman(rt[m], rv[m])
                if np.isfinite(c2):
                    cors.append(c2)
            if cors:
                skill[aid] = float(np.mean(cors))

        valid = np.isfinite(skill)
        if valid.sum() < 10:
            continue
        threshold = np.quantile(skill[valid], 1.0 - select_frac)
        selected[si, valid & (skill >= threshold)] = True

    return snap_days, selected


def improved_rating_panel(base, close, market_value, rating_events, n_authors,
                          window_months=3):
    """逐日改进评级面板：过去 3 个月被“高能力分析师”（前 50%）评级的均值。"""
    dates = pd.DatetimeIndex(base.dates)
    n_days = len(dates)
    n_stocks = len(base.codes)

    snap_days, selected = rating_skill_snapshots(rating_events, n_authors, dates)

    ev_date = rating_events["date_idx"].to_numpy()
    ev_code = rating_events["code_idx"].to_numpy()
    ev_author = rating_events["author_id"].to_numpy()
    ev_rating = rating_events["rating_score"].to_numpy(dtype=float)

    start_dates = dates - pd.DateOffset(months=window_months)
    start_idx = np.searchsorted(dates.values, start_dates.values, side="left")

    out = np.full((n_days, n_stocks), np.nan, dtype=float)
    if len(snap_days) == 0:
        return out

    for di in range(1, n_days):
        # 使用 di-1 及更早的最近一次能力筛选结果
        si = np.searchsorted(snap_days, di - 1, side="right") - 1
        if si < 0:
            continue
        lo = np.searchsorted(ev_date, start_idx[di - 1], side="left")
        hi = np.searchsorted(ev_date, di - 1, side="right")
        if hi <= lo:
            continue
        c = ev_code[lo:hi]
        a = ev_author[lo:hi]
        rt = ev_rating[lo:hi]
        keep = selected[si, a]
        if not keep.any():
            continue
        cc = c[keep]
        rr = rt[keep]
        cnt = np.bincount(cc, minlength=n_stocks).astype(float)
        s = np.bincount(cc, weights=rr, minlength=n_stocks)
        ok = cnt > 0
        out[di, ok] = s[ok] / cnt[ok]
    return out


# ---------------------------------------------------------------------------
# 分析师异常覆盖
# ---------------------------------------------------------------------------

def abnormal_coverage_panel(base, close, market_value, turnover, window=63):
    """逐日异常覆盖面板。

    对过去 3 个月的研报数、作者数、机构数分别做横截面回归，取残差后等权平均。
    回归协变量仅使用可得字段：log(流通市值)、过去 3 个月动量、过去 3 个月
    平均换手率；研报中的行业哑变量与机构持仓比例因接口未提供而省略。
    """
    dates = pd.DatetimeIndex(base.dates)
    n_days, n_stocks = close.shape
    covs = [
        np.asarray(base.get_analyst_coverage(name, "3"), dtype=float)
        for name in ("rpt_num", "author_num", "org_num")
    ]

    # 逐日横截面残差（在 t 日，使用 t 及更早的行情协变量）
    resid = [np.full((n_days, n_stocks), np.nan, dtype=float) for _ in covs]
    for t in range(window, n_days):
        # 协变量：t 日收盘后的市值、过去 3 个月动量、过去 3 个月平均换手率
        with np.errstate(invalid="ignore", divide="ignore"):
            logmv = np.log(np.where(market_value[t] > 0, market_value[t], np.nan))
        mom = close[t] / close[t - window] - 1.0
        turn = nanmean_cols(turnover[t - window + 1:t + 1])
        X = np.column_stack([logmv, mom, turn])
        for k, cov in enumerate(covs):
            y = cov[t].copy()
            # 覆盖数量缺失表示当日/窗口内无研报记录，按 0 覆盖处理
            y[~np.isfinite(y)] = 0.0
            resid[k][t] = ols_residual(y, X)

    avg = nanmean_axis0(np.stack(resid, axis=0))
    out = np.full((n_days, n_stocks), np.nan, dtype=float)
    out[1:] = avg[:-1]  # 第 di 天使用 di-1 的覆盖信息
    return out


# ---------------------------------------------------------------------------
# 盈利修正
# ---------------------------------------------------------------------------

def earnings_revision_panel(base, close, events, window=63):
    """逐日盈利修正面板：4 个子因子剔除 3 个月动量后等权合成。"""
    n_days, n_stocks = close.shape
    agg = aggregate_forecast_panels(base, events, window_months=3, min_reports=3)

    # 过去 3 个月动量（t 日）
    mom = np.full((n_days, n_stocks), np.nan, dtype=float)
    mom[window:] = close[window:] / close[:-window] - 1.0

    names = ["revmag", "upratio", "hirevmag", "hiupratio"]
    out = np.full((n_days, n_stocks), np.nan, dtype=float)
    # agg[k][di] 已只使用 di-1 及更早的研报；动量取 di-1 及更早的 3 个月收益
    for di in range(window + 1, n_days):
        t = di - 1
        stack = np.stack([ols_residual(agg[k][di], mom[t]) for k in names], axis=0)
        valid_cnt = np.sum(np.isfinite(stack), axis=0)
        avg = nanmean_axis0(stack)
        avg[valid_cnt < 2] = np.nan  # 至少两个子因子可用才合成
        out[di] = avg
    return out
