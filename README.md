# Alpha 因子研究与回测框架

本框架把工作明确拆成两条线：

1. **数据接口维护**：把外部数据整理成规范的本地 parquet，并通过 `BaseData`
   暴露给因子研究。
2. **因子研究**：**只允许通过 `BaseData` 取数**，在此基础上编写因子、评估、回测。

两条线的边界是 `BaseData`：数据维护负责“往里放数据”，因子研究负责“从里取数据”。

**数据真实性硬规则**：本项目不允许任何合成/模拟数据。`data_interface.md` 中的每个字段都必须来自真实行情下载。当前本地行情来自优矿 `market/getMktEqud` 的真实 A 股数据。

**角色工作流**：[DATA_WORKFLOW.md](DATA_WORKFLOW.md)（数据维护）、[FACTOR_WORKFLOW.md](FACTOR_WORKFLOW.md)（因子研究）。实验期间可用不同 git 分支隔离角色可见文件。

---

## 目录结构

```
alpha/
├─ base_data.py            # 唯一取数入口 BaseData
├─ calculate_factor.py     # 截面清洗 / 因子评价 / 落盘 + run_backtest
├─ backtest.py             # 分组回测与净值图（手动运行）
├─ run.py                  # 入口：读 config.xml 后调用 run_backtest
├─ config.xml              # 回测区间 / 因子模块 / 清洗配置
├─ config.md               # config.xml 字段说明
├─ DATA_WORKFLOW.md        # 数据维护角色：文件级工作流
├─ FACTOR_WORKFLOW.md      # 因子研究角色：文件级工作流
├─ GIT_BRANCH_GUIDE.md     # 分支职责、切换与文件级同步常用命令
├─ data_api_catalog.py     # 生成账号数据接口目录（api -> 表 -> 字段）
├─ data_interface.md       # BaseData 当前可用字段说明
├─ data/
│  ├─ market_getMktEqud.parquet   # 真实 A 股日行情（uqer market/getMktEqud）
│  ├─ market_getMktIdxd.parquet   # 真实指数日行情（uqer market/getMktIdxd，回测基准）
│  ├─ api_catalog.json            # 接口目录（由 data_api_catalog.py 生成）
│  ├─ account_permissions.json    # 账号权限表
│  └─ .env                        # uqer token（切勿提交）
├─ pv/                     # 因子模块
│  ├─ intern_factor.py     # 示例：20 日反转
│  └─ test_factor.py       # 示例：一个尚未修正的因子
└─ alpha/                  # 因子结果落盘
   └─ intern_factor.h5
```

---

## 一、数据接口维护

数据维护的全部目标是：**让 `BaseData` 能稳定取到干净、结构统一的本地数据**。

### 1. 本地文件命名

```
data/<接口>_<数据表>.parquet
```

- 接口只含一张表时，可用 `<接口>.parquet`。
- 当前示例：接口 `market` 的 `getMktEqud` 表 → `data/market_getMktEqud.parquet`。
- 命名必须能反查来源：看文件名就知道是哪个接口、哪张表，再去
  `data/api_catalog.json` 查字段。

当前 `data/market_getMktEqud.parquet` 为**真实行情**：优矿 `market/getMktEqud`，全部 A 股（XSHG+XSHE），2019-11-01 ~ 2023-12-29，共 1013 个交易日、5224 只股票；字段 `open/high/low/close/volume/turnover/market_value`。

`data/market_getMktIdxd.parquet` 为**真实指数行情**：优矿 `market/getMktIdxd`，8 个基准指数（`000300` 沪深300、`000905` 中证500、`000852` 中证1000、`000985` 中证全指、`000001` 上证综指、`000016` 上证50、`399006` 创业板指、`399001` 深证成指），同样覆盖 2019-11-01 ~ 2023-12-29 共 1013 个交易日；字段 `open/high/low/close/pre_close/volume/turnover_value/pct_chg`，供回测做基准与超额对比。

### 2. 文件格式

所有 parquet 统一为**长表**：

| 列 | 说明 |
| --- | --- |
| `date` | 交易日，`datetime64` |
| `code` | 股票代码，6 位 |
| 其余列 | 具体数据字段 |

### 3. `BaseData`：唯一取数入口

- 每个 `get_*` 方法对应 `data/` 下的一个 parquet。
- **文件路径写在方法内部**，不在模块级共享常量。
- 方法返回 `(t, n)` 矩阵（`t` 个交易日 × `n` 只股票），并同步设置
  `self.dates`、`self.codes`。
- 当前提供 `get_daily_data(name)`（个股）与 `get_index_data(name)`（指数基准）；
  可用字段见 [data_interface.md](data_interface.md)。
- `get_index_data` 返回 `DataFrame`（index=日期，columns=指数代码），只更新
  `self.index_dates/index_codes`，不覆盖个股面板的 `self.dates/codes`。

### 4. 新增一份数据的步骤

1. 把新数据整理成长表 parquet，按命名规则放入 `data/`。
2. 在 [base_data.py](base_data.py) 新增一个 `get_*` 方法，方法内部声明该文件路径。
3. 更新 [data_interface.md](data_interface.md)，补充字段说明。
4. （可选）若涉及新接口，运行 `data_api_catalog.py` 刷新 `data/api_catalog.json`。

> 新增 parquet 就一定要新增方法；因子研究不会也不需要直接碰 parquet。

### 5. 接口目录与账号权限

- `data/api_catalog.json`：`api → 表 → 字段` 三层字典，来自 SDK 接口元数据。
- `data/account_permissions.json`：当前账号的权限表。
- 两者由 `python data_api_catalog.py` 生成（需 `quantStrategy` 环境）。
- 注意：uqer 账号权限是**模块级扁平布尔**（如 `uqer.mkt`），并不下钻到表/字段；
  `api → 表 → 字段` 描述的是接口目录，不是逐字段授权。

---

## 二、因子研究

### 1. 铁律

- **只能通过 `BaseData` 取数。**
- 禁止在因子模块里直接 `pd.read_parquet(...)` 或直接调用 uqer 数据接口。
- 需要新字段时，走“一、数据接口维护”的流程补数据，而不是在因子代码里临时取数。

### 2. 编写因子模块

在 `pv/`（或其它包）下新建模块，提供名为 `Factor` 的类：

```python
import numpy as np
from base_data import BaseData


class Factor(BaseData):
    def __init__(self):
        BaseData.__init__(self)
        self.close = self.get_daily_data('close')
        self.alpha_matrix = [0 for _ in range(len(self.close))]

    def gen_alpha(self, di):
        # 只用 <= di-1 的信息，写入 self.alpha_matrix[di]
        ...
```

- `Factor` 继承 `BaseData`，取数全部经由 `get_daily_data`。
- `gen_alpha(di)` 逐日生成第 `di` 天的因子截面，写入 `alpha_matrix[di]`。
- 示例见 [pv/intern_factor.py](pv/intern_factor.py)（20 日反转）。

### 3. 配置

编辑 [config.xml](config.xml)：

- `factor/module`：因子模块路径（不含 `.py`），如 `pv.intern_factor`。
- `backtest/start_date`、`end_date`：评估区间。
- `clean/*`：截面清洗开关与参数（uqer 本地信号处理）。

字段说明见 [config.md](config.md)。

### 4. 运行：因子评价 + 落盘

```bash
python run.py                # 默认读 config.xml
python run.py my_conf.xml    # 指定配置
```

`run.py` → `calculate_factor.run_backtest` 会：

1. 逐日调用 `gen_alpha`，边算边输出因子向量；
2. 对配置区间做**截面清洗**（winsorize / 可选 neutralize / standardize）；
3. 打印**因子评价**：IC/ICIR、分层 G1..G10、多空、逐年 IC、decay、覆盖率、换手率；
4. 把清洗后的因子保存到 `alpha/<模块名>.h5`（key = `alpha`）。

> `run.py` 输出的是**因子评价**，不是分组回测净值。

### 5. 运行：分组回测（手动）

```bash
python backtest.py --intern_factor          # 运行后在终端选择要回测的组
python backtest.py --intern_factor --no-plot # 只出指标不画图（仍会提示选择组）
```

- 读取 `alpha/<name>.h5`，对齐个股收益后做分组回测（默认 10 组）。
- 运行后终端列出 `G1..G10` 的年化 / Sharpe / 超额，**输入组号**即可回测该组。
- 只绘制所选组的净值曲线（叠加基准），**不画多空**。
- 默认以 `000300`（沪深300）为基准，输出所选组的换手、费用与超额等指标。
- 基准与超额指标：每组给出 `excess_mean_annual`（年化超额收益）、`tracking_error`（跟踪误差）、
  `information_ratio`（信息比率）、`beta`、`alpha_annual`、`excess_annual_return`，以及基准自身的
  年化/波动/最大回撤/Sharpe。
- 换基准或关掉：`--benchmark 000905`（中证500）、`--no-benchmark`。

### 6. 日期约定

- `alpha[di]` 只使用 `di` 及之前的信息，不允许未来函数。
- 评价收益：`ret[di] = close[di] / close[di-1] - 1`。
- 回测买入滞后 `buy_lag = 1`：`di` 日信号在 `di+1` 建仓，赚取之后一段收益。

---

## 三、角色与分支隔离

为验证“数据与研究解耦”，可把两类角色放在不同分支，只保留各自需要的文件：

| 角色 | 只读 | 只写 | 可执行 |
| --- | --- | --- | --- |
| 因子研究 | `data_interface.md`、`FACTOR_WORKFLOW.md` | `pv/<因子>.py`、`config_<因子>.xml`、`requests/req_*.md` | `run.pyc`、`backtest.pyc` |
| 数据维护 | `requests/req_*.md`、`data_interface.md`、`base_data.py`、`data/`、`data_api_catalog.py`、`api_catalog.json`、`account_permissions.json`、`refference/` | `base_data.py`、`data/`、`data_interface.md`、`requests/res_*.md` | `data_api_catalog.py` |

- 分支上可把因子研究不需要的源码编译为 `.pyc` 并移除 `.py`，实现“能运行但读不到源码”。
- 请求/回执通过 `requests/`（故意不随分支切换）传递。
- 结构问题在 `main` 调整；实验永远在新分支进行。

---

## 环境

- 因子计算与清洗依赖 uqer，请在 **`quantStrategy`** 环境运行
  （Python 3.10、pandas 2.x、uqer 1.3.x）。
- 基础环境无 uqer，运行 `run.py` 的清洗阶段会失败。
- `data/.env` 存放 uqer token，仅本机使用，不要提交或外传。

---

## 快速开始

```bash
# 1) 运行因子评价并生成 alpha/<name>.h5
C:/Users/86189/anaconda3/envs/quantStrategy/python.exe run.py

# 2) 对结果做分组回测
C:/Users/86189/anaconda3/envs/quantStrategy/python.exe backtest.py --intern_factor

# 3) （可选）刷新接口目录
C:/Users/86189/anaconda3/envs/quantStrategy/python.exe data_api_catalog.py
```
