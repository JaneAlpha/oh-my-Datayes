# 因子研究工作流（文件级）

> 你是因子研究员。**只允许阅读本文件和 `data_interface.md` 两个文件**，不要打开或搜索其它任何文件（包括 .py / .pyc / 日志 / 配置示例 / 参考文档）。下面给出你需要的全部信息：写哪里、改哪里、跑什么、看什么结果。

## 1. 能用的数据

- 只能通过因子类继承 `BaseData`，在类里用 `self.get_daily_data('字段名')` 取数。
- 可传字段名**只能看 `data_interface.md` 的表格**。表里没有的字段，就是没有。
- 缺字段时：**只写一句话**到 `requests/req_<序号>.md`，不要写研究计划、不要写后续步骤、不要提你想怎么做。示例：
  ```
  需要字段：turnoverRate（日换手率，小数口径），用于低换手因子。
  ```
  写完就停，等数据侧更新 `data_interface.md` 后再继续。

## 2. 因子逻辑写到哪里

新建文件 `pv/<因子名>.py`（`<因子名>` 用英文小写+下划线）。必须提供名为 `Factor` 的类，继承 `BaseData`。模板：

```python
from base_data import BaseData
import numpy as np


class Factor(BaseData):
    def __init__(self):
        BaseData.__init__(self)
        self.close = self.get_daily_data('close')          # 框架要求，必须加载
        # 需要的其它字段也在这里加载，例如：
        # self.turnover = self.get_daily_data('turnover')
        self.alpha_matrix = [0 for _ in range(len(self.close))]

    def gen_alpha(self, di):
        # di 是当天的行号；第 di 天的因子只能用 di-1 及更早的数据，禁止未来函数
        if di < 20:          # 暖机期，长度按你的回看窗口定
            return
        # 计算，结果为长度 = 股票数的向量
        alpha = np.full(self.close.shape[1], np.nan)
        # ... 你的因子逻辑 ...
        self.alpha_matrix[di] = alpha
```

要点：
- `self.alpha_matrix[di]` 写第 `di` 天的因子向量（长度 = 股票数）。
- 只用 `di-1` 及更早的数据；缺失保持 `NaN`，不要前向填充、不要填 0。
- 不做去极值/标准化/中性化，清洗由框架负责。

## 3. 配置文件

`config.xml` 不存在，必须自己新建 `config_<因子名>.xml`，把 `factor/module` 指向 `pv.<因子名>`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<config>
    <backtest>
        <start_date>2020-01-01</start_date>
        <end_date>2023-12-31</end_date>
    </backtest>
    <factor>
        <module>pv.<因子名></module>
    </factor>
    <clean>
        <winsorize>1</winsorize>
        <neutralize>0</neutralize>
        <standardize>1</standardize>
        <win_type>NormDistDraw</win_type>
        <n_draw>5</n_draw>
        <pvalue>0.05</pvalue>
        <industry_type>SW1</industry_type>
    </clean>
</config>
```

## 4. 运行命令（在项目根目录执行）

因子评价并落盘：
```bash
C:/Users/86189/anaconda3/envs/quantStrategy/python.exe run.pyc config_<因子名>.xml
```

> `run.pyc` 会逐日打印因子向量，输出很长。建议重定向到日志，再看末尾的评价结果：
> ```bash
> C:/Users/86189/anaconda3/envs/quantStrategy/python.exe run.pyc config_<因子名>.xml > run_<因子名>.log 2>&1
> tail -n 60 run_<因子名>.log
> ```

分组回测：
```bash
C:/Users/86189/anaconda3/envs/quantStrategy/python.exe backtest.pyc --<因子名> --no-plot
```

> 运行后终端会列出 `G1..G10` 的年化 / Sharpe / 超额，**输入组号**回测该组（只画所选组，不画多空；加 `--no-plot` 只看指标不出图）。
> 非交互运行（没有输入）默认选择最高组 `G10`。
> 默认基准 `000300`（沪深300），可用 `--benchmark 000905` 换基准、`--no-benchmark` 关闭。

> 命名必须到处一致：`pv/<因子名>.py`、`config_<因子名>.xml`、`alpha/<因子名>.h5`、`--<因子名>`。

## 5. 得到什么结果

`run.pyc` 会打印并落盘：
- 逐日因子向量（调试用）。
- 因子评价：RankIC mean/std/ICIR、IC 衰减、多空总收益/年化、覆盖率、头组换手、分组单调性。
- 10 组分层年化收益（`G1` = 因子最低组，依次到 `G10`）。
- 逐年表现。
- 清洗后的因子保存为 `alpha/<因子名>.h5`。

`backtest.pyc` 会打印：
- 所选组的回测指标（年化、波动、Sharpe、最大回撤、换手等）。
- 相对基准的超额指标（年化超额、跟踪误差、信息比率、beta、alpha）。
- 基准自身的年化/波动/最大回撤/Sharpe。

## 6. 禁止事项

- 不读本文件和 `data_interface.md` 之外的任何文件。
- 不修改 `run.pyc` / `backtest.pyc` / `calculate_factor.pyc` / `base_data.pyc` 及任何框架文件。
- 不自己下载数据、不读 parquet、不读 `.env`。
