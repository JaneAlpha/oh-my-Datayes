from base_data import BaseData
import numpy as np


class Factor(BaseData):
    def __init__(self):
        BaseData.__init__(self)
        self.close = self.get_daily_data('close')
        self.alpha_matrix = [0 for _ in range(len(self.close))]

    def gen_alpha(self, di):
        # 需要 di-20 .. di-1 共 20 个交易日收盘价
        if di < 20:
            return

        # 只用 di-1 及以前的数据, 避免未来函数
        close = self.close[:di, :]
        last = close[di - 1]
        base = close[di - 20]

        # 20 日收益率取相反数; 除零/无效值统一转成 NaN
        with np.errstate(divide='ignore', invalid='ignore'):
            ret = last / base - 1.0
        ret = np.asarray(ret, dtype=float)
        ret[~np.isfinite(ret)] = np.nan

        self.alpha_matrix[di] = -ret
