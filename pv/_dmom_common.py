"""D-MOM（方向动量）公共计算工具。

研报：西部证券《动量因子改进之“方向动量”》（2025-09-15）。

模型（线性概率模型 LPM）：
    r+_{i,t} = δ0 + δ1*IV_{i,t-1} + δ2*r_m,t-1
               + Σ_j (βP_j * P^j_{i,t-1} + βN_j * N^j_{i,t-1}) + u
其中 r+ 为“下一期收益率是否为正”的哑变量，j ∈ {月, 周, 日}；
P/N 分别为正/负收益持续期，最长持续期分别为 12 个月、12 周、12 天。
模型预测值 P(r>0) 即方向动量（D-MOM）因子；增强版再加入个股上一期收益率。

本实现的口径调整：
1. 本地样本仅 2019-11 ~ 2023-12，无法像研报一样用 36 个月初始窗口训练。
   这里采用扩展窗口、最少 12 个月（252 个交易日）训练，并按月重新拟合，
   以保留足够的样本外评价区间。
2. 研报为月频因子。本地框架为日频，这里预测“未来 21 个交易日收益为正”的
   概率，等价于月度方向概率；因子逐日更新，但每月只用上月末及更早的标签
   训练，避免未来函数。
3. 特质方差 IV 直接使用 ``get_specific_risk()`` 的 SRISK（年化特质波动率
   百分比）平方，替代研报中 CAPM 残差方差；接口口径见 data_interface.md。
4. 市场收益率取沪深 300（000300）日收益；周/月收益用 5/21 个交易日近似，
   持续期在非重叠周期上计算并前向映射到日频（只映射历史值，不看未来）。
5. 缺失保持 NaN，不做前向填充；不做去极值/标准化/中性化（框架负责）。
"""

import numpy as np
import pandas as pd

from pv._analyst_common import month_end_indices


# ---------------------------------------------------------------------------
# 持续期
# ---------------------------------------------------------------------------

def _daily_duration(ret, cap=12):
    """日度正/负收益持续期。缺失收益日沿用前一持续期（不引入未来信息）。"""
    n_days, n_stocks = ret.shape
    pos_dur = np.zeros((n_days, n_stocks), dtype=np.float32)
    neg_dur = np.zeros((n_days, n_stocks), dtype=np.float32)
    last_p = np.zeros(n_stocks, dtype=np.float32)
    last_n = np.zeros(n_stocks, dtype=np.float32)
    for d in range(1, n_days):
        r = ret[d]
        valid = np.isfinite(r)
        pos = valid & (r > 0)
        neg = valid & (r <= 0)
        last_p = np.where(pos, np.minimum(last_p + 1, cap),
                          np.where(neg, 0, last_p)).astype(np.float32)
        last_n = np.where(neg, np.minimum(last_n + 1, cap),
                          np.where(pos, 0, last_n)).astype(np.float32)
        pos_dur[d] = last_p
        neg_dur[d] = last_n
    return pos_dur, neg_dur


def _period_duration(close, period, cap=12):
    """周/月度正负收益持续期。

    以 ``period`` 个交易日为一个非重叠周期，只在周期末更新持续期；
    两个周期之间的交易日沿用最近一次周期末的值。
    """
    n_days, n_stocks = close.shape
    pos_dur = np.zeros((n_days, n_stocks), dtype=np.float32)
    neg_dur = np.zeros((n_days, n_stocks), dtype=np.float32)
    last_p = np.zeros(n_stocks, dtype=np.float32)
    last_n = np.zeros(n_stocks, dtype=np.float32)
    for d in range(period, n_days):
        if d % period == 0:
            r = close[d] / close[d - period] - 1.0
            valid = np.isfinite(r)
            pos = valid & (r > 0)
            neg = valid & (r <= 0)
            last_p = np.where(pos, np.minimum(last_p + 1, cap),
                              np.where(neg, 0, last_p)).astype(np.float32)
            last_n = np.where(neg, np.minimum(last_n + 1, cap),
                              np.where(pos, 0, last_n)).astype(np.float32)
        pos_dur[d] = last_p
        neg_dur[d] = last_n
    return pos_dur, neg_dur


# ---------------------------------------------------------------------------
# 特征与模型
# ---------------------------------------------------------------------------

def build_dmom_features(base, close, specific_risk, idx_close, enhanced=False):
    """构建 LPM 设计矩阵。

    返回 F: (n_days, n_stocks, k)。F[t] 的所有元素只使用 t-1 及更早的数据，
    因此可用于预测第 t 天开始的未来收益方向。
    """
    n_days, n_stocks = close.shape

    # 日收益；t 日收益由 t-1 收盘计算，但作为标签时只用于训练
    ret = np.full((n_days, n_stocks), np.nan, dtype=np.float64)
    ret[1:] = close[1:] / close[:-1] - 1.0

    # 市场日收益，对齐到股票面板
    mret = np.full(n_days, np.nan, dtype=np.float64)
    mret[1:] = idx_close[1:] / idx_close[:-1] - 1.0

    pos_d, neg_d = _daily_duration(ret, cap=12)
    pos_w, neg_w = _period_duration(close, period=5, cap=12)
    pos_m, neg_m = _period_duration(close, period=21, cap=12)

    # 全部特征滞后一期：features[t] 用 t-1 的值
    def lag(x):
        out = np.full_like(x, np.nan, dtype=np.float32)
        out[1:] = x[:-1]
        return out

    # 特质方差：SRISK 为年化波动率百分比，平方后转为方差（小数口径）
    iv = np.full((n_days, n_stocks), np.nan, dtype=np.float32)
    sr = specific_risk[:-1] / 100.0
    iv[1:] = (sr * sr).astype(np.float32)

    rm = np.full((n_days, n_stocks), np.nan, dtype=np.float32)
    rm[1:] = mret[:-1, None].astype(np.float32)

    feats = [
        iv,
        rm,
        lag(pos_m), lag(pos_w), lag(pos_d),
        lag(neg_m), lag(neg_w), lag(neg_d),
    ]
    names = ["IV", "Rm", "Pm", "Pw", "Pd", "Nm", "Nw", "Nd"]

    if enhanced:
        # 个股上一期月度收益：t 日使用 close[t-1]/close[t-22]-1
        stock_mom = np.full((n_days, n_stocks), np.nan, dtype=np.float32)
        stock_mom[22:] = close[21:-1] / close[:-22] - 1.0
        feats.append(stock_mom)
        names.append("StockMom")

    F = np.stack(feats, axis=2).astype(np.float32)
    return F, names


def _forward_sign_label(close, horizon=21):
    """未来 horizon 个交易日收益是否为正；标签只在训练时使用。"""
    n_days, n_stocks = close.shape
    y = np.full((n_days, n_stocks), np.nan, dtype=np.float32)
    if n_days <= horizon:
        return y
    fwd = close[horizon:] / close[:-horizon] - 1.0
    label = np.where(np.isfinite(fwd), (fwd > 0).astype(np.float32), np.nan)
    y[:-horizon] = label
    return y


def _fit_lpm(F, y, cutoff, horizon=21, min_train=252):
    """用截至 cutoff 且标签已知的样本拟合 LPM，返回系数（含截距）。

    标签 y[t] 使用 t 到 t+horizon 的收益，因此只用 t <= cutoff-horizon 的样本。
    """
    end = cutoff - horizon
    if end < min_train:
        return None
    k = F.shape[2]
    XtX = np.zeros((k + 1, k + 1), dtype=np.float64)
    Xty = np.zeros(k + 1, dtype=np.float64)
    n_used = 0
    for t in range(2, end + 1):
        X = F[t]
        yt = y[t]
        mask = np.isfinite(yt) & np.all(np.isfinite(X), axis=1)
        if mask.sum() < k + 2:
            continue
        Xm = np.column_stack([np.ones(mask.sum()), X[mask]])
        XtX += Xm.T @ Xm
        Xty += Xm.T @ yt[mask]
        n_used += int(mask.sum())
    if n_used < k + 2:
        return None
    try:
        beta = np.linalg.solve(XtX, Xty)
    except np.linalg.LinAlgError:
        beta = np.linalg.pinv(XtX) @ Xty
    return beta


def dmom_panel(base, close, specific_risk, idx_close, enhanced=False,
               horizon=21, min_train=252):
    """逐日 D-MOM / 增强 D-MOM 面板（未来 horizon 日上涨概率的线性预测）。"""
    n_days, n_stocks = close.shape
    F, _ = build_dmom_features(base, close, specific_risk, idx_close,
                               enhanced=enhanced)
    y = _forward_sign_label(close, horizon=horizon)

    panel = np.full((n_days, n_stocks), np.nan, dtype=np.float64)
    ends = month_end_indices(base.dates)

    prev_end = -1
    for me in ends:
        start = prev_end + 1
        # 当前月的因子值用上一个月末及更早的数据训练
        if prev_end >= 0:
            beta = _fit_lpm(F, y, cutoff=prev_end, horizon=horizon,
                            min_train=min_train)
            if beta is not None:
                for di in range(start, me + 1):
                    X = F[di]
                    mask = np.all(np.isfinite(X), axis=1)
                    if not mask.any():
                        continue
                    pred = X[mask] @ beta[1:] + beta[0]
                    panel[di, mask] = pred
        prev_end = me

    return panel
