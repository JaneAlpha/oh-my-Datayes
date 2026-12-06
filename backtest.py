"""回测层。

核心 run() 只接受信号矩阵，不认识"因子"：
    signal: (t, n)，0/1（选中/未选）或 -1/0/1（多/空）
    ret:    (t, n)，与 signal 对齐的持有期收益
    universe: (n,) 或 (t, n) 的股票池 mask，None 表示全市场
截面等权，不做组合优化、风险剥离。成本按换手计。

因子 -> 信号、价格 -> 对齐收益，都放在这一层的适配函数里
（group_signal / long_short_signal / forward_return），
这样换因子、换执行假设都不用动回测核心。
"""

import numpy as np
import pandas as pd


def load_alpha(path, key="alpha"):
    """读取 save_alpha 保存的因子：返回 index=日期、columns=代码 的 DataFrame。"""
    return pd.read_hdf(path, key=key)


def _as_mask(universe, shape):
    if universe is None:
        return np.ones(shape, dtype=bool)
    u = np.asarray(universe, dtype=bool)
    if u.ndim == 1:
        u = np.broadcast_to(u, shape)
    return u


def _group_codes(row, ngrp, valid):
    """单日按因子值等分 ngrp 组，返回 -1..ngrp-1；无效为 -1。"""
    codes = np.full(row.size, -1, dtype=np.int8)
    m = np.isfinite(row) & valid
    idx = np.where(m)[0]
    if idx.size == 0:
        return codes
    order = idx[np.argsort(row[idx], kind="mergesort")]
    codes[order] = (np.arange(idx.size) * ngrp) // idx.size
    return codes


def group_signal(alpha, group, ngrp=10, universe=None):
    """因子 -> 第 group 组（1..ngrp，1=最低，ngrp=最高）的 0/1 信号。"""
    if not 1 <= group <= ngrp:
        raise ValueError(f"group 必须在 1..{ngrp}")
    alpha = np.asarray(alpha, dtype=float)
    u = _as_mask(universe, alpha.shape)
    signal = np.zeros(alpha.shape, dtype=np.uint8)
    for i in range(alpha.shape[0]):
        signal[i] = _group_codes(alpha[i], ngrp, u[i]) == (group - 1)
    return signal


def long_short_signal(alpha, ngrp=10, universe=None):
    """因子 -> 最高组 +1、最低组 -1 的信号。"""
    alpha = np.asarray(alpha, dtype=float)
    u = _as_mask(universe, alpha.shape)
    signal = np.zeros(alpha.shape, dtype=np.int8)
    for i in range(alpha.shape[0]):
        codes = _group_codes(alpha[i], ngrp, u[i])
        signal[i] = (codes == ngrp - 1).astype(np.int8) - (codes == 0).astype(np.int8)
    return signal


def forward_return(close, buy_lag=1):
    """把收盘价适配成与信号对齐的持有期收益。

    ret[di] = close[di + buy_lag + 1] / close[di + buy_lag] - 1

    信号 di 用 di-1 及以前的信息；默认 buy_lag=1：
        在 di+1 日成交，持有到 di+2，赚 di+1 -> di+2 这一期。
    buy_lag=0 则退化为 di 日成交、赚 di -> di+1（更激进的执行假设）。
    """
    close = np.asarray(close, dtype=float)
    t = close.shape[0]
    out = np.full(close.shape, np.nan)
    if buy_lag + 1 < t:
        with np.errstate(divide="ignore", invalid="ignore"):
            out[: t - buy_lag - 1] = close[buy_lag + 1:] / close[buy_lag: t - 1] - 1
    out[~np.isfinite(out)] = np.nan
    return out


def _forward_return_1d(close, buy_lag=1):
    """一维价格序列的前瞻收益，口径与 forward_return 完全一致（供基准使用）。"""
    close = np.asarray(close, dtype=float)
    t = close.shape[0]
    out = np.full(t, np.nan)
    if buy_lag + 1 < t:
        with np.errstate(divide="ignore", invalid="ignore"):
            out[: t - buy_lag - 1] = close[buy_lag + 1:] / close[buy_lag: t - 1] - 1
    out[~np.isfinite(out)] = np.nan
    return out


def _perf(ret):
    """单条日收益序列的绩效指标（与 run 的绩效口径一致）。"""
    ret = np.asarray(ret, dtype=float)
    ret = ret[np.isfinite(ret)]
    n = ret.size
    if n == 0:
        return dict(total_return=np.nan, annual_return=np.nan, annual_vol=np.nan,
                    sharpe=np.nan, max_drawdown=np.nan, days=0)
    nav = np.cumprod(1.0 + ret)
    peak = np.maximum.accumulate(nav)
    dd = nav / peak - 1.0
    std = np.std(ret, ddof=1) if n > 1 else np.nan
    return dict(
        total_return=float(nav[-1] - 1.0),
        annual_return=float(nav[-1] ** (252.0 / n) - 1.0) if nav[-1] > 0 else np.nan,
        annual_vol=float(std * np.sqrt(252)) if np.isfinite(std) else np.nan,
        sharpe=float(np.mean(ret) / std * np.sqrt(252)) if std and std > 0 else np.nan,
        max_drawdown=float(dd.min()),
        days=int(n),
    )


def _relative_metrics(group_ret, bench_ret):
    """分组收益相对基准的超额 / 跟踪误差 / 信息比率 / beta / alpha（日频，年化）。"""
    m = np.isfinite(group_ret) & np.isfinite(bench_ret)
    if m.sum() < 2:
        return dict(excess_mean_annual=np.nan, tracking_error=np.nan,
                    information_ratio=np.nan, beta=np.nan, alpha_annual=np.nan)
    g, b = group_ret[m], bench_ret[m]
    ex = g - b
    mu, sd = ex.mean(), ex.std(ddof=1)
    vb = b.var(ddof=1)
    beta = float(np.cov(g, b, ddof=1)[0, 1] / vb) if vb > 0 else np.nan
    alpha_daily = mu - beta * b.mean() if np.isfinite(beta) else np.nan
    return dict(
        excess_mean_annual=float(mu * 252),
        tracking_error=float(sd * np.sqrt(252)) if sd > 0 else np.nan,
        information_ratio=float(mu / sd * np.sqrt(252)) if sd > 0 else np.nan,
        beta=beta,
        alpha_annual=float(alpha_daily * 252) if np.isfinite(alpha_daily) else np.nan,
    )


def run(signal, ret, dates=None, universe=None, commission=0.0):
    """核心回测：截面等权，返回逐日表现和指标。

    signal: (t,n) 0/1 或 -1/0/1；ret: (t,n) 对齐收益；
    universe: None / (n,) / (t,n)；commission: 单位换手成本。
    """
    signal = np.asarray(signal, dtype=float)
    ret = np.asarray(ret, dtype=float)
    if signal.shape != ret.shape:
        raise ValueError("signal 与 ret 形状必须一致")
    u = _as_mask(universe, signal.shape)

    eligible = (signal != 0) & u & np.isfinite(ret)
    raw = np.where(eligible, signal, 0.0)
    denom = np.abs(raw).sum(axis=1, keepdims=True)
    weights = np.divide(raw, denom, out=np.zeros_like(raw), where=denom > 0)
    gross_ret = (weights * np.where(eligible, ret, 0.0)).sum(axis=1)

    prev = np.vstack([np.zeros((1, signal.shape[1])), weights[:-1]])
    turnover = 0.5 * np.abs(weights - prev).sum(axis=1)
    cost = turnover * commission
    net_ret = gross_ret - cost

    nav = np.cumprod(1.0 + net_ret)
    peak = np.maximum.accumulate(nav)
    drawdown = nav / peak - 1.0

    n = int(np.isfinite(net_ret).sum())
    std = np.std(net_ret, ddof=1) if n > 1 else np.nan
    max_dd = float(drawdown.min()) if n else np.nan
    annual = float(nav[-1] ** (252.0 / n) - 1.0) if n and nav[-1] > 0 else np.nan

    metrics = {
        "total_return": float(nav[-1] - 1.0) if n else np.nan,
        "annual_return": annual,
        "annual_vol": float(std * np.sqrt(252)) if np.isfinite(std) else np.nan,
        "sharpe": float(np.mean(net_ret) / std * np.sqrt(252)) if std and std > 0 else np.nan,
        "max_drawdown": max_dd,
        "calmar": float(annual / abs(max_dd)) if max_dd and max_dd < 0 and np.isfinite(annual) else np.nan,
        "win_rate": float((net_ret > 0).mean()) if n else np.nan,
        "avg_turnover": float(turnover.mean()),
        "days": n,
    }

    index = pd.DatetimeIndex(dates) if dates is not None else np.arange(len(net_ret))
    daily = pd.DataFrame({
        "gross_ret": gross_ret,
        "cost": cost,
        "net_ret": net_ret,
        "nav": nav,
        "drawdown": drawdown,
        "turnover": turnover,
        "n_long": (raw > 0).sum(axis=1),
        "n_short": (raw < 0).sum(axis=1),
    }, index=index)
    return {"daily": daily, "metrics": metrics}


def run_group(alpha, close, group, dates, ngrp=10, buy_lag=1,
              universe=None, commission=0.0):
    """单组回测：选第 group 组等权持有。"""
    ret = forward_return(close, buy_lag=buy_lag)
    signal = group_signal(alpha, group, ngrp=ngrp, universe=universe)
    return run(signal, ret, dates, universe=universe, commission=commission)


def group_backtest(alpha, close, dates, ngrp=10, buy_lag=1,
                   universe=None, commission=0.0):
    """分组回测：1..ngrp 每组各跑一次，外加最高组-最低组多空。"""
    alpha = np.asarray(alpha, dtype=float)
    ret = forward_return(close, buy_lag=buy_lag)

    rows, daily = [], {}
    for g in range(1, ngrp + 1):
        signal = group_signal(alpha, g, ngrp=ngrp, universe=universe)
        res = run(signal, ret, dates, universe=universe, commission=commission)
        rows.append(dict(res["metrics"], group=g))
        daily[f"G{g}"] = res["daily"]["net_ret"]

    ls_res = run(long_short_signal(alpha, ngrp=ngrp, universe=universe),
                 ret, dates, universe=universe, commission=commission)

    index = pd.DatetimeIndex(dates) if dates is not None else np.arange(alpha.shape[0])
    return {
        "summary": pd.DataFrame(rows).set_index("group"),
        "daily": pd.DataFrame(daily, index=index),
        "long_short": ls_res,
    }


def _align_alpha(alpha_df, close_full, dates_full, codes_full):
    """把 alpha（index=日期, columns=代码）对齐到行情面板，返回 (alpha矩阵, 行位置)。"""
    codes = [str(c) for c in codes_full]
    a = alpha_df.reindex(columns=codes)
    idx = np.searchsorted(dates_full, a.index.values)
    if idx.size == 0 or idx[-1] >= len(dates_full) or \
            not np.array_equal(dates_full[idx], a.index.values):
        raise ValueError("alpha 的日期不在行情日历中（需为连续交易日）")
    return a.values, idx


def backtest_alpha(alpha_df, close_full, dates_full, codes_full, ngrp=10,
                   buy_lag=1, universe=None, commission=0.0,
                   bench_close=None, benchmark=None):
    """手工回测：读入 alpha 宽表 + 全行情，在 alpha 的日期区间上跑 1..ngrp 组及多空。

    收益用全样本 close 计算前瞻收益后再按 alpha 日期取行，
    保证区间最后几天也能拿到持有期收益。

    bench_close: 与 dates_full 等长的基准指数收盘价（1D），给定时加入基准与
        超额指标（超额收益、跟踪误差、信息比率、beta、alpha）。
    benchmark: 基准名称/代码，仅用于输出展示。
    """
    alpha, idx = _align_alpha(alpha_df, close_full, dates_full, codes_full)
    ret = forward_return(close_full, buy_lag=buy_lag)[idx]
    dates = alpha_df.index

    bench_ret = None
    if bench_close is not None:
        bench_ret = _forward_return_1d(bench_close, buy_lag=buy_lag)[idx]

    rows, daily = [], {}
    for g in range(1, ngrp + 1):
        signal = group_signal(alpha, g, ngrp=ngrp, universe=universe)
        res = run(signal, ret, dates, universe=universe, commission=commission)
        row = dict(res["metrics"], group=g)
        if bench_ret is not None:
            row.update(_relative_metrics(res["daily"]["net_ret"].values, bench_ret))
        rows.append(row)
        daily[f"G{g}"] = res["daily"]["net_ret"]

    ls_res = run(long_short_signal(alpha, ngrp=ngrp, universe=universe),
                 ret, dates, universe=universe, commission=commission)

    result = {
        "summary": pd.DataFrame(rows).set_index("group"),
        "daily": pd.DataFrame(daily, index=dates),
        "long_short": ls_res,
    }

    if bench_ret is not None:
        bench_perf = _perf(bench_ret)
        bench_nav = (1.0 + np.nan_to_num(bench_ret)).cumprod()
        # 各组的“相对基准年化超额”= 组合年化 - 基准年化（复利口径）
        result["summary"]["excess_annual_return"] = (
            result["summary"]["annual_return"] - bench_perf["annual_return"]
        )
        result["summary"]["bench_annual_return"] = bench_perf["annual_return"]
        result["benchmark"] = {
            "name": benchmark or "",
            "metrics": bench_perf,
            "daily": pd.DataFrame({"bench_ret": bench_ret, "bench_nav": bench_nav},
                                  index=dates),
        }
        # 多空组合通常市场中性，基准只作参考：附在 long_short.daily 里
        ls_daily = ls_res["daily"]
        ls_daily["bench_ret"] = bench_ret
        ls_daily["excess_ret"] = ls_daily["net_ret"] - bench_ret

    return result


def plot_backtest(bt, title="Backtest NAV (net)"):
    """画分组净值曲线 + 多空净值曲线，返回 matplotlib Figure。"""
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    group_nav = (1.0 + bt["daily"]).cumprod()
    for c in group_nav.columns:
        axes[0].plot(group_nav.index, group_nav[c], lw=1, label=c)
    if "benchmark" in bt:
        bm = bt["benchmark"]
        axes[0].plot(group_nav.index, bm["daily"]["bench_nav"],
                     color="black", lw=1.6, ls="--", label=f"BENCH {bm['name']}")
    axes[0].set_title("10 Groups NAV (net)")
    axes[0].set_xlabel("date")
    axes[0].set_ylabel("nav")
    axes[0].grid(alpha=0.3)
    axes[0].legend(ncol=2, fontsize=8)

    ls_daily = bt["long_short"]["daily"]
    axes[1].plot(ls_daily.index, ls_daily["nav"], color="crimson", lw=1.2, label="long-short")
    axes[1].set_title("Long-Short NAV (net)")
    axes[1].set_xlabel("date")
    axes[1].set_ylabel("nav")
    axes[1].grid(alpha=0.3)
    axes[1].legend(fontsize=9)

    fig.suptitle(title)
    fig.tight_layout()
    return fig


USAGE = """用法: python backtest.py --<因子名> [选项]

示例:
  python backtest.py --intern_factor
  python backtest.py --factor intern_factor --group 3
  python backtest.py intern_factor --no-plot

因子名必填，对应文件 alpha/<因子名>.h5。
选项:
  --factor NAME     因子名（等价写法 --NAME）
  --alpha PATH      覆盖 alpha 文件路径（默认 alpha/<因子名>.h5，相对当前目录）
  --group all|1..N|ls   默认 all
  --ngrp N          分组数，默认 10
  --buy-lag N       默认 1（di+1 成交，赚 di+1->di+2）
  --commission X    单位换手成本，默认 0.0005
  --benchmark CODE  基准指数代码，默认 000300（沪深300）
                    可选 000905 中证500 / 000852 中证1000 / 000985 中证全指
                    000001 上证综指 / 000016 上证50 / 399006 创业板指 / 399001 深证成指
  --no-benchmark    不做基准/超额对比
  --no-plot         不弹图
"""


def _parse_cli(argv):
    import os

    opts = {"factor": None, "alpha": None, "group": "all", "ngrp": 10,
            "buy_lag": 1, "commission": 0.0005, "benchmark": "000300",
            "no_benchmark": False, "no_plot": False}
    need_value = {"--factor": ("factor", str), "--alpha": ("alpha", str),
                  "--group": ("group", str), "--ngrp": ("ngrp", int),
                  "--buy-lag": ("buy_lag", int), "--commission": ("commission", float),
                  "--benchmark": ("benchmark", str)}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(USAGE)
            raise SystemExit(0)
        if a in need_value:
            if i + 1 >= len(argv):
                raise SystemExit(f"参数 {a} 缺少值\n{USAGE}")
            key, cast = need_value[a]
            opts[key] = cast(argv[i + 1])
            i += 2
        elif a == "--no-plot":
            opts["no_plot"] = True
            i += 1
        elif a == "--no-benchmark":
            opts["no_benchmark"] = True
            i += 1
        elif a.startswith("--") and len(a) > 2:
            # 简写：--intern_factor 等价于 --factor intern_factor
            opts["factor"] = a[2:]
            i += 1
        elif not a.startswith("-"):
            opts["factor"] = a
            i += 1
        else:
            raise SystemExit(f"未知参数: {a}\n{USAGE}")

    if not opts["factor"]:
        raise SystemExit("必须显式指定因子名称，例如：python backtest.py --intern_factor\n" + USAGE)
    if opts["alpha"] is None:
        # 默认在 alpha/ 下找因子文件（相对当前运行目录）
        opts["alpha"] = os.path.join("alpha", f"{opts['factor']}.h5")
    return opts


def main():
    import os
    import matplotlib.pyplot as plt

    from base_data import BaseData

    args = _parse_cli(__import__("sys").argv[1:])

    if not os.path.exists(args["alpha"]):
        import difflib
        import glob
        avail = sorted(os.path.splitext(os.path.basename(p))[0]
                       for p in glob.glob(os.path.join("alpha", "*.h5")))
        hint = ("可用因子: " + ", ".join(avail)) if avail else "alpha/ 下暂无 .h5 文件"
        msg = f"找不到因子文件: {args['alpha']}\n{hint}"
        near = difflib.get_close_matches(args["factor"], avail, n=1, cutoff=0.5) if avail else []
        if near:
            msg += f"\n你是不是想用: --{near[0]}"
        raise SystemExit(msg)

    alpha_df = load_alpha(args["alpha"])
    bd = BaseData()
    close_full = bd.get_daily_data("close")

    bench_close = None
    bench_name = None
    if not args["no_benchmark"]:
        index_close = bd.get_index_data("close")
        code = str(args["benchmark"])
        if code not in index_close.columns:
            raise SystemExit(
                f"未知基准指数: {code}\n可选: "
                + ", ".join(map(str, index_close.columns))
            )
        # 对齐到股票交易日历，保证基准与个股收益在同一交易日网格上
        bench_close = index_close[code].reindex(pd.DatetimeIndex(bd.dates)).values
        bench_name = code

    bt = backtest_alpha(alpha_df, close_full, bd.dates, bd.codes,
                        ngrp=args["ngrp"], buy_lag=args["buy_lag"],
                        commission=args["commission"],
                        bench_close=bench_close, benchmark=bench_name)

    print(f"factor={args['factor']}  alpha={args['alpha']}  days={len(alpha_df)}  "
          f"buy_lag={args['buy_lag']}  commission={args['commission']}")
    if args["group"] == "ls":
        print("=== 多空 ===")
        for k, v in bt["long_short"]["metrics"].items():
            print(f"  {k:14s} {v}")
    elif args["group"] == "all":
        print("=== 分组回测（net）===")
        print(bt["summary"].round(4).to_string())
        print("=== 多空 ===")
        for k, v in bt["long_short"]["metrics"].items():
            print(f"  {k:14s} {v}")
    else:
        g = int(args["group"])
        print(f"=== 第 {g} 组（net）===")
        print(bt["summary"].loc[g].round(4).to_string())

    if "benchmark" in bt:
        bm = bt["benchmark"]
        m = bm["metrics"]
        print(f"=== 基准 {bm['name']} ===")
        print(f"  年化={m['annual_return']:.2%}  波动={m['annual_vol']:.2%}  "
              f"最大回撤={m['max_drawdown']:.2%}  Sharpe={m['sharpe']:.2f}")

    if not args["no_plot"]:
        plot_backtest(bt, title=args["factor"])
        plt.show()


if __name__ == "__main__":
    main()
