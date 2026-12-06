import importlib
import os
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# 因子清洗（按日截面）：去极值 / 中性化 / 标准化直接调用 uqer 本地信号处理函数
# （uqer.winsorize / uqer.neutralize / uqer.standardize），不再自造轮子。
# 这些函数以“单日截面、index=ticker/secID 的 Series”为单位处理，
# 因此清洗层按日遍历，把 (t, n) 矩阵的行转成 Series 交给 uqer。
# 缺失值保持 NaN，交给 uqer 的 skipna 逻辑跳过，不做填充。
# ---------------------------------------------------------------------------

def _to_matrix(alpha):
    """把 list/ndarray 统一成 (t, n) float 矩阵；无法识别的行填 NaN。"""
    if isinstance(alpha, np.ndarray):
        return alpha.astype(float, copy=True)
    rows = list(alpha)
    n = next((r.shape[0] for r in rows if isinstance(r, np.ndarray)), None)
    if n is None:
        return np.asarray(rows, dtype=float)
    mat = np.full((len(rows), n), np.nan)
    for i, r in enumerate(rows):
        if isinstance(r, np.ndarray):
            mat[i] = r
    return mat


def _mask_invalid(alpha):
    """inf 统一成 NaN；NaN 保留。"""
    alpha[~np.isfinite(alpha)] = np.nan
    return alpha


def _load_token():
    """从 data/.env 读取 uqer token（键名含 token，值去掉外层引号）。"""
    env = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", ".env")
    if not os.path.exists(env):
        return None
    with open(env, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            if "token" in key.lower():
                return val.strip().strip('"').strip("'")
    return None


_UQER_READY = False


def _uqer():
    """惰性初始化 uqer client；只有清洗阶段需要 uqer。

    uqer 1.3.39 内部仍调用 pandas 的 Series.iteritems（pandas>=2 已移除），
    这里补一个兼容别名，避免调用时 AttributeError。
    """
    global _UQER_READY
    import uqer
    if not hasattr(pd.Series, "iteritems"):
        pd.Series.iteritems = pd.Series.items
    if not _UQER_READY:
        token = _load_token()
        if not token:
            raise RuntimeError("data/.env 中未找到 uqer token")
        uqer.Client(token=token)
        _UQER_READY = True
    return uqer


def clean_alpha(alpha, codes=None, dates=None, *,
                winsorize=True, neutralize=False, standardize=True,
                win_type="NormDistDraw", n_draw=5, pvalue=0.05,
                industry_type="SW1", exclude_style_list=None,
                progress=False):
    """因子清洗流水线（按日截面）：掩码 -> uqer 去极值 -> uqer 中性化 -> uqer 标准化。

    codes: (n,) 股票代码（ticker 或 secID），作为 uqer 处理函数的 index。
    dates: (t,) 交易日；neutralize 用 dates[di-1]（信息截止日）作基准日。
    neutralize=True 需联网、真实代码、账户具备通联风险模型权限，默认关闭。
    progress=True: 每条截面清洗（标准化）完成后立即打印“日期 + 该日清洗后向量”，
                   使逐行输出发生在标准化之后，而不是先把原始因子打印完再卡在清洗。
    """
    alpha = _to_matrix(alpha)
    alpha = _mask_invalid(alpha)

    t, n = alpha.shape
    codes = np.arange(n) if codes is None else np.asarray(codes)
    uq = _uqer()
    out = alpha.copy()

    for i in range(t):
        row = alpha[i]
        valid = np.isfinite(row)
        # uqer 的 winsorize/standardize 要求截面长度 > 1，只有 1 个有效值时不处理
        if valid.sum() >= 2:
            idx = codes[valid]

            # 1) 去极值：交给 uqer（NormDistDraw / QuantileDraw）
            if winsorize:
                s = pd.Series(row[valid], index=idx)
                s = uq.winsorize(s, win_type=win_type, n_draw=n_draw, pvalue=pvalue)
                row = row.copy()
                row[valid] = s.reindex(idx).values
            else:
                row = row.copy()

            # 缺失值保持 NaN：后续只在有效值构成的截面上处理
            s = pd.Series(row[valid], index=idx)

            # 2) 中性化：交给 uqer（通联风险模型 + 行业），要求 >= 11 只
            if neutralize and valid.sum() >= 11:
                if dates is None:
                    raise ValueError("neutralize=True 需要传入 dates")
                day = pd.Timestamp(dates[max(i - 1, 0)]).strftime("%Y%m%d")
                s = uq.neutralize(s, day, industry_type=industry_type,
                                  exclude_style_list=exclude_style_list or [])

            # 3) 标准化：交给 uqer
            if standardize:
                s = uq.standardize(s)

            result = row.copy()
            result[valid] = np.asarray(s.reindex(idx))
            out[i] = result

        # 该日截面清洗（含标准化）完成后再逐行输出，避免“先打印原始值、后卡在清洗”
        if progress:
            label = (pd.Timestamp(dates[i]).strftime("%Y-%m-%d")
                     if dates is not None else str(i))
            print(label, out[i], flush=True)
    return out

# ---------------------------------------------------------------------------
# 因子评价：IC / ICIR / 分层收益 / 多空 / 逐年表现
# 口径：alpha[di]（信息 <= di-1）对应 ret[di] = close[di]/close[di-1]-1，同日对齐。
# ---------------------------------------------------------------------------

def _rankdata(x):
    """平均秩（处理并列），x 为一维无 NaN 数组。"""
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(x.size, dtype=float)
    ranks[order] = np.arange(1, x.size + 1, dtype=float)
    xs = x[order]
    i = 0
    while i < x.size:
        j = i + 1
        while j < x.size and xs[j] == xs[i]:
            j += 1
        if j - i > 1:
            ranks[order[i:j]] = (i + 1 + j) / 2.0
        i = j
    return ranks


def _xs_corr(a, b, method="spearman", min_count=10):
    """单日截面相关系数；有效样本不足或某一侧为常数时返回 NaN。"""
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < min_count:
        return np.nan
    x, y = a[m], b[m]
    if np.all(x == x[0]) or np.all(y == y[0]):
        return np.nan
    if method == "spearman":
        x, y = _rankdata(x), _rankdata(y)
    x = x - x.mean()
    y = y - y.mean()
    denom = np.sqrt((x * x).sum() * (y * y).sum())
    return float((x * y).sum() / denom) if denom > 0 else np.nan


def _forward_return(close, horizon):
    """信号日 di 的前瞻 horizon 日收益：close[di-1+horizon]/close[di-1] - 1。"""
    t = close.shape[0]
    fwd = np.full_like(close, np.nan, dtype=float)
    if horizon < t:
        with np.errstate(divide="ignore", invalid="ignore"):
            fwd[1:t - horizon + 1] = close[horizon:t] / close[:t - horizon] - 1
    fwd[~np.isfinite(fwd)] = np.nan
    return fwd


def _group_codes(row, ngrp):
    """单日按因子值等分 ngrp 组，返回 -1..ngrp-1；无效为 -1。"""
    codes = np.full(row.size, -1, dtype=np.int8)
    idx = np.where(np.isfinite(row))[0]
    if idx.size == 0:
        return codes
    order = idx[np.argsort(row[idx], kind="mergesort")]
    codes[order] = (np.arange(idx.size) * ngrp) // idx.size
    return codes


def evaluate_factor(alpha, close, dates, ngrp=10, horizons=(1, 5, 10, 20), min_count=10):
    """因子评价，返回结果 dict 并打印摘要。

    alpha: (t,n) 清洗后因子；close: (t,n)；dates: (t,) 交易日。
    """
    alpha = _to_matrix(alpha)
    close = np.asarray(close, dtype=float)
    dates = pd.DatetimeIndex(dates)
    t, n = alpha.shape

    ret = _forward_return(close, 1)

    rank_ic = np.array([_xs_corr(alpha[i], ret[i], "spearman", min_count) for i in range(t)])
    pearson_ic = np.array([_xs_corr(alpha[i], ret[i], "pearson", min_count) for i in range(t)])

    def _ic_summary(ic):
        ic = ic[np.isfinite(ic)]
        if ic.size == 0:
            return dict(mean=np.nan, std=np.nan, ir=np.nan, positive=np.nan,
                        t_stat=np.nan, n=0)
        mean, std = ic.mean(), ic.std(ddof=1)
        ir = mean / std if std > 0 else np.nan
        return dict(mean=mean, std=std, ir=ir, positive=float((ic > 0).mean()),
                    t_stat=ir * np.sqrt(ic.size) if np.isfinite(ir) else np.nan,
                    n=int(ic.size))

    ic_summary = _ic_summary(rank_ic)

    # 分层
    group_codes = np.empty((t, n), dtype=np.int8)
    for i in range(t):
        group_codes[i] = _group_codes(alpha[i], ngrp)

    group_ret = np.full((t, ngrp), np.nan)
    for i in range(t):
        g = group_codes[i]
        ok = (g >= 0) & np.isfinite(ret[i])
        if not ok.any():
            continue
        sums = np.bincount(g[ok], weights=ret[i][ok], minlength=ngrp)
        cnts = np.bincount(g[ok], minlength=ngrp)
        group_ret[i] = np.where(cnts > 0, sums / np.maximum(cnts, 1), np.nan)

    # 用 1 基编号，与回测层“第 1..ngrp 组”一致：G1=因子最低组，G{ngrp}=最高组
    cols = [f"G{k}" for k in range(1, ngrp + 1)]
    group_daily = pd.DataFrame(group_ret, index=dates, columns=cols)
    group_cum = pd.DataFrame(np.nan_to_num(group_ret), index=dates, columns=cols).add(1).cumprod().sub(1)

    days = np.isfinite(group_ret).sum(axis=0)
    total = np.nanprod(1.0 + group_ret, axis=0) - 1.0
    annual = np.power(1.0 + total, 252.0 / np.maximum(days, 1)) - 1.0
    mean_daily = np.nanmean(group_ret, axis=0)
    group_summary = pd.DataFrame({
        "mean_daily": mean_daily,
        "total_return": total,
        "annual_return": annual,
        "days": days,
    }, index=cols)
    monotonicity = _xs_corr(np.arange(ngrp, dtype=float), mean_daily, "spearman", min_count=3)

    # 多空：最高组 - 最低组，各半仓（毛敞口 1）
    ls = (group_ret[:, -1] - group_ret[:, 0]) / 2.0
    ls_nav = np.cumprod(1.0 + np.nan_to_num(ls))
    running_max = np.maximum.accumulate(ls_nav)
    ls_dd = ls_nav / running_max - 1.0
    n_ls = int(np.isfinite(ls).sum())
    ls_std = np.nanstd(ls)
    ls_summary = {
        "total_return": float(ls_nav[-1] - 1.0),
        "annual_return": float(ls_nav[-1] ** (252.0 / n_ls) - 1.0) if n_ls else np.nan,
        "max_drawdown": float(ls_dd.min()),
        "sharpe": float(np.nanmean(ls) / ls_std * np.sqrt(252)) if ls_std > 0 else np.nan,
        "n": n_ls,
    }
    long_short = pd.DataFrame({"ret": ls, "nav": ls_nav, "drawdown": ls_dd}, index=dates)

    # 逐年表现
    years = dates.year.values
    rows = []
    for y in np.unique(years):
        m = years == y
        s = _ic_summary(rank_ic[m])
        rows.append({
            "year": int(y),
            "days": int(m.sum()),
            "ic_mean": s["mean"],
            "icir": s["ir"],
            "top_return": float(np.nanprod(1.0 + group_ret[m, -1]) - 1.0),
            "bottom_return": float(np.nanprod(1.0 + group_ret[m, 0]) - 1.0),
            "long_short_return": float(np.nanprod(1.0 + ls[m]) - 1.0),
        })
    yearly = pd.DataFrame(rows).set_index("year")

    # IC 衰减（不同持有期）
    decay = {}
    for h in horizons:
        fwd = _forward_return(close, h)
        ic_h = np.array([_xs_corr(alpha[i], fwd[i], "spearman", min_count) for i in range(t)])
        decay[h] = np.nanmean(ic_h)
    ic_decay = pd.Series(decay, name="ic_mean")

    # 覆盖率、头组换手
    coverage = float(np.isfinite(alpha).sum(axis=1).mean() / n)
    top = group_codes == (ngrp - 1)
    changes = np.abs(np.diff(top.astype(np.int8), axis=0)).sum(axis=1)
    sizes = top[1:].sum(axis=1)
    turn = np.divide(changes, 2.0 * sizes,
                     out=np.full(changes.shape, np.nan), where=sizes > 0)
    turnover = float(np.nanmean(turn))

    result = {
        "ic": pd.DataFrame({"rank_ic": rank_ic, "pearson_ic": pearson_ic}, index=dates),
        "ic_summary": ic_summary,
        "yearly": yearly,
        "ic_decay": ic_decay,
        "group_daily": group_daily,
        "group_cum": group_cum,
        "group_summary": group_summary,
        "monotonicity": monotonicity,
        "long_short": long_short,
        "long_short_summary": ls_summary,
        "coverage": coverage,
        "turnover": turnover,
    }

    _print_eval(result)
    return result


def _print_eval(r):
    s = r["ic_summary"]
    print("=== 因子评价 ===")
    print(f"RankIC  mean={s['mean']:.4f}  std={s['std']:.4f}  ICIR={s['ir']:.3f}  "
          f"IC>0={s['positive']:.1%}  t={s['t_stat']:.2f}  N={s['n']}")
    print("IC 衰减:", {h: round(float(v), 4) for h, v in r["ic_decay"].items()})
    ls = r["long_short_summary"]
    print(f"多空: 总收益={ls['total_return']:.2%}  年化={ls['annual_return']:.2%}  "
          f"最大回撤={ls['max_drawdown']:.2%}  Sharpe={ls['sharpe']:.2f}")
    print(f"覆盖率={r['coverage']:.1%}  头组换手={r['turnover']:.1%}  分组单调性={r['monotonicity']:.3f}")
    print("10 组分层（年化收益 %，G1=因子最低组）:")
    print((r["group_summary"]["annual_return"] * 100).round(2).to_string())
    print("逐年表现:")
    print(r["yearly"].to_string(float_format=lambda x: f"{x:.4f}"))

ALPHA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "alpha")


def save_alpha(alpha, dates, codes, name="cleaned_alpha"):
    """清洗后的因子保存为 alpha/<name>.h5（key='alpha'）。

    存成宽表：index=交易日，columns=股票代码。后续单独回测读回：
        pd.read_hdf(path, key="alpha")  ->  (t, n) DataFrame
    """
    df = pd.DataFrame(_to_matrix(alpha),
                      index=pd.DatetimeIndex(dates),
                      columns=np.asarray(codes))
    df.index.name = "date"
    os.makedirs(ALPHA_DIR, exist_ok=True)
    path = os.path.join(ALPHA_DIR, f"{name}.h5")
    df.to_hdf(path, key="alpha", mode="w")
    print(f"[save_alpha] saved -> {path}  shape={df.shape}")
    return path


def load_config(path):
    root = ET.parse(path).getroot()

    def _flag(name, default):
        txt = root.findtext(f"clean/{name}")
        if txt is None:
            return default
        return txt.strip().lower() in ("1", "true", "yes", "y", "on")

    def _num(name, default, cast=float):
        txt = root.findtext(f"clean/{name}")
        return default if txt is None else cast(txt.strip())

    def _str(name, default):
        txt = root.findtext(f"clean/{name}")
        return default if txt is None else txt.strip()

    return {
        "start_date": root.findtext("backtest/start_date").strip(),
        "end_date": root.findtext("backtest/end_date").strip(),
        "factor_module": root.findtext("factor/module").strip(),
        # 清洗参数：缺省时 winsorize/standardize 开、neutralize 关
        "clean": {
            "winsorize": _flag("winsorize", True),
            "neutralize": _flag("neutralize", False),
            "standardize": _flag("standardize", True),
            "win_type": _str("win_type", "NormDistDraw"),
            "n_draw": _num("n_draw", 5, int),
            "pvalue": _num("pvalue", 0.05, float),
            "industry_type": _str("industry_type", "SW1"),
        },
    }


def resolve_factor_class(dotted):
    return getattr(importlib.import_module(dotted), "Factor")


def run_backtest(config):
    factor = resolve_factor_class(config["factor_module"])()

    start = np.searchsorted(factor.dates, np.datetime64(config["start_date"]))
    end = np.searchsorted(factor.dates, np.datetime64(config["end_date"]), side="right") - 1
    # 只对配置的 [start_date, end_date] 区间清洗、评价、落盘，
    # 避免把区间外的空占位行混进 IC/逐年/覆盖率。
    window = slice(start, end + 1)
    cc = config.get("clean", {})

    # 1) 先逐日生成因子向量（不在这里打印，避免“先打印原始值、后卡在清洗”）。
    for di in range(start, end + 1):
        factor.gen_alpha(di)

    # 2) 清洗（去极值/中性化/标准化，逐日截面）。会先触发 uqer 登录；
    #    每条截面清洗（标准化）完成后立即打印该日结果，逐行输出即发生在标准化之后。
    print("逐日因子向量（清洗后 1×n，逐日输出）:", flush=True)
    with np.printoptions(linewidth=200):
        alpha = clean_alpha(
            factor.alpha_matrix[window], factor.codes, factor.dates[window],
            winsorize=cc.get("winsorize", True),
            neutralize=cc.get("neutralize", False),
            standardize=cc.get("standardize", True),
            win_type=cc.get("win_type", "NormDistDraw"),
            n_draw=cc.get("n_draw", 5),
            pvalue=cc.get("pvalue", 0.05),
            industry_type=cc.get("industry_type", "SW1"),
            progress=True,
        )
    evaluate_factor(alpha, factor.close[window], factor.dates[window])
    save_alpha(alpha, factor.dates[window], factor.codes,
               name=config["factor_module"].split(".")[-1])
