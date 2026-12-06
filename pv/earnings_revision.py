"""分析师盈利修正因子（Earnings Revision）。

研报来源：华泰证券《博采众长：分析师预期类因子初探》（2024-12-03）。
原始因子由 4 个子因子构成，均回看过去 3 个月：
    1. 普通修正幅度  RevMag    = 所有分析师 FY2 盈利修正幅度的均值
    2. 普通上调占比  UpRatio   = 盈利预测上调的研报数 / 研报总数
    3. 高创新性修正幅度 HIRevMag = 高创新性盈利修正幅度的均值
    4. 高创新性上调占比 HIUpRatio = 高创新性盈利上调的研报数 / 研报总数

高创新性修正：本次盈利预测同时高于（或同时低于）“该分析师上次预测”与
“当时的一致预期”，即分析师没有简单跟随市场共识。

对 4 个子因子分别以过去 3 个月动量为自变量做横截面回归，取残差，再等权合成：
    EarnRev = mean( residual(RevMag), residual(UpRatio),
                    residual(HIRevMag), residual(HIUpRatio) )

实现细节与口径调整：
- 第 di 天只使用 publish_date <= dates[di-1] 的研报，无未来函数。
- 修正幅度 = (本次 FY2 净利润 - 上次 FY2 净利润) / |上次 FY2 净利润|，
  缩尾到 [-0.25, 0.25]（与 AFR 一致）。
- 一致预期取研报发布日的 ``con_profit_fy12`` 面板值，单位与 ``fore_profit``
  同为万元。
- 上调占比的分母使用“可计算修正的研报数”，而非全部研报数：本地接口只提供
  研报明细，缺少修正的首篇研报无法判断上调/下调，若计入分母会系统性低估
  上调占比。高创新性上调占比使用同一分母，保证两者可比。
- 剔除动量时使用过去 63 个交易日收益率（约 3 个月），仅做横截面回归，不做
  行业/市值中性化（框架负责）。
- 4 个子因子中至少 2 个可用才合成；缺失保持 NaN，不填充。
"""

from base_data import BaseData
import numpy as np

from pv._analyst_common import (
    build_forecast_events,
    earnings_revision_panel,
    index_close_aligned,
)


class Factor(BaseData):
    WINDOW_MONTHS = 3
    MIN_REPORTS = 3
    MOM_WINDOW = 63  # 约 3 个月

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        n_days = self.close.shape[0]

        idx_close = index_close_aligned(self, "000300")
        events = build_forecast_events(self, self.close, idx_close)
        self.earn_rev = earnings_revision_panel(
            self, self.close, events, window=self.MOM_WINDOW
        )

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # panel[di] 已只使用 di-1 及更早的数据
        if di < 1:
            return
        self.alpha_matrix[di] = self.earn_rev[di]
