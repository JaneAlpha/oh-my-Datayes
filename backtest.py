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
                   buy_lag=1, universe=None, commission=0.0):
    """手工回测：读入 alpha 宽表 + 全行情，在 alpha 的日期区间上跑 1..ngrp 组及多空。

    收益用全样本 close 计算前瞻收益后再按 alpha 日期取行，
    保证区间最后几天也能拿到持有期收益。
    """
    alpha, idx = _align_alpha(alpha_df, close_full, dates_full, codes_full)
    ret = forward_return(close_full, buy_lag=buy_lag)[idx]
    dates = alpha_df.index

    rows, daily = [], {}
    for g in range(1, ngrp + 1):
        signal = group_signal(alpha, g, ngrp=ngrp, universe=universe)
        res = run(signal, ret, dates, universe=universe, commission=commission)
        rows.append(dict(res["metrics"], group=g))
        daily[f"G{g}"] = res["daily"]["net_ret"]

    ls_res = run(long_short_signal(alpha, ngrp=ngrp, universe=universe),
                 ret, dates, universe=universe, commission=commission)

    return {
        "summary": pd.DataFrame(rows).set_index("group"),
        "daily": pd.DataFrame(daily, index=dates),
        "long_short": ls_res,
    }


def plot_backtest(bt, title="Backtest NAV (net)"):
    """画分组净值曲线 + 多空净值曲线，返回 matplotlib Figure。"""
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    group_nav = (1.0 + bt["daily"]).cumprod()
    for c in group_nav.columns:
        axes[0].plot(group_nav.index, group_nav[c], lw=1, label=c)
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
  --no-plot         不弹图
"""


def _parse_cli(argv):
    import os

    opts = {"factor": None, "alpha": None, "group": "all", "ngrp": 10,
            "buy_lag": 1, "commission": 0.0005, "no_plot": False}
    need_value = {"--factor": ("factor", str), "--alpha": ("alpha", str),
                  "--group": ("group", str), "--ngrp": ("ngrp", int),
                  "--buy-lag": ("buy_lag", int), "--commission": ("commission", float)}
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

    bt = backtest_alpha(alpha_df, close_full, bd.dates, bd.codes,
                        ngrp=args["ngrp"], buy_lag=args["buy_lag"],
                        commission=args["commission"])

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

    if not args["no_plot"]:
        plot_backtest(bt, title=args["factor"])
        plt.show()


if __name__ == "__main__":
    main()
