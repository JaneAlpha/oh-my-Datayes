"""REV（短期反转）因子。

研报来源：西部证券《日度量价因子的统一线性框架》。
表中定义：过去 21 个交易日的日收益率（即短期反转）。
实现：
    past_ret_{i,t} = close_{i,di-1} / close_{i,di-21} - 1
    REV_{i,t} = - past_ret_{i,t}
取负号是为了保持“反转因子”的标准方向：过去跌得越多，因子值越高。
表中的表述未显式写符号，这里按反转因子的通用方向处理并在此说明。

数据可得性调整：
    无。仅使用日频 close，回看 21 个交易日。
"""

from base_data import BaseData
import numpy as np


class Factor(BaseData):
    WINDOW = 21

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        n_days, n_stocks = self.close.shape
        self.n_stocks = n_stocks
        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # 第 di 天只用 di-1 及更早；过去 21 日累计收益 = close[di-1]/close[di-1-21]-1
        if di < self.WINDOW + 1:
            return
        past_ret = self.close[di - 1] / self.close[di - 1 - self.WINDOW] - 1.0
        # 反转方向：过去收益越低（越跌），因子值越高
        alpha = -past_ret
        self.alpha_matrix[di] = alpha
