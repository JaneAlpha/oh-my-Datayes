"""分析师综合因子（Analyst Composite）。

研报来源：华泰证券《博采众长：分析师预期类因子初探》（2024-12-03）。
研报将三个分析师因子等权合成：
    AnalystComposite = mean( 分析师异常覆盖, 改进评级, 分析师盈利修正 )

实现细节与口径调整：
- 三个子因子完全按本项目的 ``pv/abnormal_coverage.py``、
  ``pv/improved_rating.py``、``pv/earnings_revision.py`` 口径重算，
  第 di 天均只使用 di-1 及更早的数据。
- 三个子因子量纲差异很大（异常覆盖为回归残差计数、改进评级为 1~7 的评级
  分数、盈利修正为修正幅度/占比），直接算术平均会被评级分数主导。为使
  “等权”真正成立，这里先在每个交易日的横截面上把各子因子转成百分位排名
  （0~1），再等权平均。该排名仅用于子因子合成，最终因子的去极值/标准化
  仍由框架负责。
- 至少 2 个子因子当日可用才合成；否则保持 NaN，不填充。
- 改进评级子因子缺 PE/PB、ROE 异象，只用可得的小市值与反转异象；异常覆盖
  子因子缺行业与机构持仓协变量。详细口径见各子因子文件顶部说明。
"""

from base_data import BaseData
import numpy as np

from pv._analyst_common import (
    abnormal_coverage_panel,
    build_forecast_events,
    build_rating_events,
    cs_percentile_rank,
    earnings_revision_panel,
    improved_rating_panel,
    index_close_aligned,
    nanmean_axis0,
)


class Factor(BaseData):
    WINDOW = 63

    def __init__(self):
        BaseData.__init__(self)
        self.close = np.asarray(self.get_daily_data("close"), dtype=float)
        self.market_value = np.asarray(
            self.get_daily_data("market_value"), dtype=float
        )
        self.turnover = np.asarray(self.get_daily_data("turnover"), dtype=float)
        n_days, n_stocks = self.close.shape

        # 子因子 1：异常覆盖
        abn = abnormal_coverage_panel(
            self, self.close, self.market_value, self.turnover,
            window=self.WINDOW,
        )

        # 子因子 2：改进评级
        rating_events, n_authors = build_rating_events(
            self, self.close, self.market_value
        )
        imp = improved_rating_panel(
            self, self.close, self.market_value,
            rating_events, n_authors, window_months=3,
        )

        # 子因子 3：盈利修正
        idx_close = index_close_aligned(self, "000300")
        events = build_forecast_events(self, self.close, idx_close)
        earn = earnings_revision_panel(self, self.close, events, window=self.WINDOW)

        # 逐日横截面百分位排名后等权合成
        self.composite = np.full((n_days, n_stocks), np.nan, dtype=float)
        for di in range(1, n_days):
            subs = np.stack([
                cs_percentile_rank(abn[di]),
                cs_percentile_rank(imp[di]),
                cs_percentile_rank(earn[di]),
            ], axis=0)
            valid_cnt = np.sum(np.isfinite(subs), axis=0)
            avg = nanmean_axis0(subs)
            avg[valid_cnt < 2] = np.nan
            self.composite[di] = avg

        self.alpha_matrix = [0 for _ in range(n_days)]

    def gen_alpha(self, di):
        # composite[di] 的三个子因子均只使用 di-1 及更早的数据
        if di < 1:
            return
        self.alpha_matrix[di] = self.composite[di]
