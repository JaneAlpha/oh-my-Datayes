"""MaxRet（最高单日收益率 / MAX）因子。

研报来源：西部证券《日度量价因子的统一线性框架》。
表中定义：过去 21 个交易日的日收益率最大值。
实现：
    max_ret_{i,t} = max_{d in [di-21, di-1]} r_{i,d}
    MaxRet_{i,t} = - max_ret_{i,t}
取负号是为了保持“彩票型股票（MAX）”异象的标准方向：过去最高单日涨幅越大，
因子值越低。表中未显式写符号，这里按 MAX 因子通用方向处理并说明。

数据可得性调整：
    无。仅使用日频 close，回看 21 个交易日。
"""

from base_data import BaseData
import numpy as np


def _nanmax_cols(mat):
    """按列求最大值；整列全 NaN 返回 NaN，且不触发告警。"""
    valid = np.isfinite(mat)
    any_valid = valid.any(axis=0)
    # 把无效值替换为 -inf 后取最大，避免 np.nanmax 的全 NaN 告警
    filled = np.where(valid, mat, -np.inf)
    maxv = filled.max(axis=0)
    out = np.full(mat.shape[1], np.nan, dtype=float)
    out[any_valid] = maxv[any_valid]
    return out


class Factor(BaseData):
    WINDOW = 21

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        n_days, n_stocks = self.close.shape
        self.n_stocks = n_stocks

        # 日收益率：t 日只用 t-1 收盘
        self.ret = np.full((n_days, n_stocks), np.nan, dtype=float)
        self.ret[1:] = self.close[1:] / self.close[:-1] - 1.0

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只用 di-1 及更早：窗口 [di-WINDOW, di-1]
        if di < self.WINDOW + 1:
            return
        window = self.ret[di - self.WINDOW:di]
        max_ret = _nanmax_cols(window)
        # 彩票异象方向：最高单日收益越大，因子值越低
        alpha = -max_ret
        self.alpha_matrix[di] = alpha
