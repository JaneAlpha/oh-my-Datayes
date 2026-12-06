"""分析师异常覆盖因子（Abnormal Analyst Coverage）。

研报来源：华泰证券《博采众长：分析师预期类因子初探》（2024-12-03）。
研报每月底统计个股过去 3 个月的覆盖研报数、覆盖作者数、覆盖机构数，分别
对市值、行业、动量、换手率、机构持仓比例回归，取残差后等权合成：
    AbnCov = mean( residual(研报数), residual(作者数), residual(机构数) )

实现细节与口径调整：
- 第 di 天使用 di-1 及更早的覆盖面板（``get_analyst_coverage(name, '3')``
  已是过去 3 个月滚动值），无未来函数。
- 覆盖数量缺失表示窗口内无研报记录，按 0 覆盖处理；这是因子定义本身要求
  的“无覆盖 = 0”，不是普通缺失填充。
- 回归协变量只使用 ``data_interface.md`` 可得的字段：
      log(流通市值)、过去 3 个月收益率、过去 3 个月平均换手率。
  研报中的行业哑变量与机构持仓比例在本地接口中不可得，故省略；这是与研报
  的主要口径差异，特此说明。
- 截面回归含截距；残差保留缺失（协变量不全的股票为 NaN）。
- 不做去极值/标准化/中性化（框架负责）。
"""

from base_data import BaseData
import numpy as np

from pv._analyst_common import abnormal_coverage_panel


class Factor(BaseData):
    WINDOW = 63  # 约 3 个月

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        self.market_value = np.asarray(
            self.get_daily_data("market_value"), dtype=float
        )
        self.turnover = np.asarray(self.get_daily_data("turnover"), dtype=float)
        n_days = self.close.shape[0]

        self.abn_cov = abnormal_coverage_panel(
            self, self.close, self.market_value, self.turnover,
            window=self.WINDOW,
        )

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # panel[di] 已只使用 di-1 及更早的数据
        if di < 1:
            return
        self.alpha_matrix[di] = self.abn_cov[di]
