# AGENTS.md — 项目接续与协作指南

> 面向**任何接手本项目的智能体 / 开发者**：读完本文件即可继续工作，无需再翻会话历史。
> 本项目由**多角色 + git 分支隔离**协作完成，`main` 是协调与结构分支。
> 若本文件与 `README.md` / `DATA_WORKFLOW.md` / `FACTOR_WORKFLOW.md` / `GIT_BRANCH_GUIDE.md` 冲突，以那几份“角色工作流”为准；本文件负责把它们串起来并沉淀经验。

---

## 0. 一分钟速览

- **目标**：解耦的 A 股因子研究/回测平台。数据维护与因子研究以 `BaseData` 为唯一边界。
- **数据真实性硬规则**：**禁止任何合成/模拟/占位数据**；`data_interface.md` 里的每个字段都必须来自真实优矿（UQER）下载。
- **三条分支**：
  - `main`：协调 / 结构 / 文档，保留全部源码与汇总。
  - `exp/data-maint-01`：数据维护，只有 `base_data.py` 等取数相关文件。
  - `exp/factor-research-01`：因子研究，框架为已编译 `.pyc`（读不到源码），加 `pv/*.py` 因子与 `config_*.xml`。
- **通信信箱**：`requests/req_*.md`（需求）与 `requests/res_*.md`（回执），被 `.gitignore` 忽略而**跨分支共享**。
- **运行环境**：Python 3.10 + pandas 2.x + uqer 1.3.x。建议使用 conda 环境 `quantStrategy`：先 `conda activate quantStrategy`，之后统一用 `python`（不要写死解释器绝对路径）。
- **五条铁律**：
  1. **不整分支 `merge`**，统一用文件级 `git checkout <分支> -- <文件>` 同步。
  2. **改源码后必须重编译 `.pyc`**（因子分支靠 `.pyc` 运行）。
  3. **绝不打印/提交 token**（`data/.env`）。
  4. **因子角色只读** `FACTOR_WORKFLOW.md` 与 `data_interface.md`。
  5. **不新建分支**（当前阶段要求在既有 `exp/*` 分支上做），结构改动才回 `main`。

---

## 1. 目录与分支布局

### 1.1 目录（`main` 视角）

```
alpha/
├─ AGENTS.md               # 本文件：项目接续与协作指南
├─ README.md               # 平台总览、数据维护/因子研究两条线
├─ GIT_BRANCH_GUIDE.md      # 分支职责、切换、文件级同步、常见坑
├─ DATA_WORKFLOW.md         # 数据维护角色：文件级工作流 + 实测下载配方
├─ FACTOR_WORKFLOW.md       # 因子研究角色：文件级工作流
├─ base_data.py             # 唯一取数入口 BaseData
├─ calculate_factor.py      # 截面清洗 / 因子评价 / 落盘 + run_backtest
├─ backtest.py              # 分组回测、交互选组、基准与超额
├─ run.py                   # 入口：读 config*.xml -> run_backtest
├─ config.xml / config.md   # 默认配置与字段说明
├─ data_api_catalog.py      # 生成 api->表->字段 目录与账号权限
├─ data_interface.md        # BaseData 当前可用字段说明（因子角色可读）
├─ data/                    # 本地真实数据（parquet/.env/json，均不入库）
├─ pv/                      # 因子模块（每个因子一个 <名>.py，含 Factor 类）
├─ alpha/                   # 因子落盘 alpha/<名>.h5（不入库）
└─ requests/                # 需求/回执信箱（不入库，跨分支共享）
```

### 1.2 三条分支各自保留什么（**故意不同**）

| 分支 | 角色 | 追踪的核心文件 |
| --- | --- | --- |
| `main` | 管理 / 汇总 | 全部源码（`run.py`/`backtest.py`/`calculate_factor.py`/`base_data.py`）+ 全部文档 + 示例 `pv/` |
| `exp/data-maint-01` | 数据维护 | `base_data.py`、`data_api_catalog.py`、`data_interface.md`、`DATA_WORKFLOW.md`、`README.md`、`refference/` |
| `exp/factor-research-01` | 因子研究 | `run.pyc`/`backtest.pyc`/`calculate_factor.pyc`/`base_data.pyc`、`data_interface.md`、`FACTOR_WORKFLOW.md`、`pv/*.py`、`config_*.xml` |

- **`.pyc` 隔离**：因子分支把框架 `.pyc` 编译好后 `git rm -f *.py`，只保留 `.pyc`，实现“能运行但读不到源码”。
- `.pyc` 被 `.gitignore` 忽略，提交必须 `git add -f`。
- 因为三条分支文件布局不同，**整分支 merge 会误删文件**——只能文件级同步（见 §6）。

### 1.3 被 `.gitignore` 忽略、但跨分支物理共享的文件

切换分支时这些文件**不会变**（它们不属于任何分支，只是工作目录里的文件）：

```
data/.env              # uqer token（只读取，禁止打印）
data/*.parquet         # 本地真实数据
data/account_permissions.json
alpha/*.h5             # 因子结果
requests/              # 需求/回执信箱
因子数据接口查询与权限核对.xlsx
*.log                  # 运行日志
__pycache__/ *.pyc
```

> 因此：**数据落盘、因子 h5、信箱内容都无需在分支间“同步”**；真正需要同步的只有被追踪的代码/文档。

---

## 2. 环境与运行

- 先激活环境 `conda activate quantStrategy`（或等价的 venv/解释器），之后所有 Python 命令统一写作 `python <脚本>`。
- **路径一律用相对路径**：所有命令都在项目根目录（本文件所在目录）执行，脚本/配置/数据均用相对路径（如 `config_<名>.xml`、`alpha/<名>.h5`），不写死本机绝对路径，便于跨平台与多人协作。
- 清洗阶段依赖 uqer（登录、`winsorize`/`neutralize`/`standardize`），基础环境无 uqer 会失败。
- token 从 `data/.env` 读取（键名含 `token`），**只用于初始化 SDK，禁止 echo/print/写日志**。
- 大任务用后台跑并重定向日志：`python run.pyc config_<名>.xml > run_<名>.log 2>&1`，再看 `tail`。

---

## 3. 数据模型（BaseData）

### 3.1 规范网格

- 交易日历：`t = 1013`，`2019-11-01 ~ 2023-12-29`（真实交易日）。
- 股票池：`n = 5224` 只 A 股（XSHG+XSHE）。
- 面板型 getter 返回 `(t, n)` 矩阵，并同步设置 `self.dates` / `self.codes`；`NaN` = 当日无记录（未上市/停牌/无覆盖）。

### 3.2 文件命名与格式

- `data/<接口>_<数据表>.parquet`（接口只有一张表时可 `data/<接口>.parquet`）。
- 统一**长表**：至少 `date`（datetime64）、`code`（6 位字符串）两列，其余为字段列；`(date, code)` 唯一无重复。
- `BaseData` 每个 `get_*` 方法**在方法内部声明**自己的文件路径。

### 3.3 当前数据清单与 getter（`data_interface.md` 为准）

| 文件 | 行数 | getter / 返回 |
| --- | --- | --- |
| `market_getMktEqud.parquet` | 4,536,166 | `get_daily_data(name)` → `(1013,5224)`；`open/high/low/close/volume/turnover/market_value` |
| `market_getMktIdxd.parquet` | 8,104 | `get_index_data(name)` → `DataFrame(1013,8)`；8 个指数；**只更新 `index_dates/index_codes`，不覆盖个股面板** |
| `equity_getRMSriskDay.parquet` | 4,536,166 | `get_specific_risk()` → `(1013,5224)`，SRISK 年化特质波动率% |
| `researchReport_getResConSecFy12.parquet` | 4,536,166 | `get_consensus_data(name)` → `(1013,5224)`；`con_profit_fy12`(万元)/`con_eps_fy12` |
| `researchReport_getResRrForeDataStock.parquet` | 732,291 | `get_analyst_forecast_detail(fy2_only)` → 长表 DF（`publish_date,code,author,org_id,report_id,info_stock_id,fore_year,fore_type,fore_profit,is_fy2`） |
| `researchReport_getResRrRatingAdjust.parquet` | 370,367 | `get_analyst_rating_detail()` → 长表 DF（`date,code,author,org_id,report_id,rating_raw,rating_score`，7/5/3/2/1） |
| `researchReport_getResRrRatingStat.parquet` | 11,096,931 | `get_analyst_coverage(name, stat_type)` → `(1013,5224)` 稀疏面板；`name∈{rpt_num,author_num,org_num,buy_num_add_num_rpt,...}`，`stat_type∈{'1','3','6'}` |

> 细节、单位、NaN 语义、覆盖范围全部以 `data_interface.md` 为准；新增数据必读 `DATA_WORKFLOW.md` §4 的**实测下载配方**（含优矿真实字段名与坑）。

---

## 4. 框架内部（`main` 源码）

### 4.1 因子模块契约

- `pv/<名>.py` 提供 `class Factor(BaseData)`：
  - `__init__` 里 `BaseData.__init__(self)`，加载所需字段（**必须**加载 `close`），初始化 `self.alpha_matrix = [0]*n_days`。
  - `gen_alpha(di)`：第 `di` 天只能使用 `di-1` 及更早的数据（**无未来函数**），把长度 `n` 的向量写入 `self.alpha_matrix[di]`。
  - 缺失保持 `NaN`，不前向填充、不填 0（因子定义明确需要 0 覆盖时须在文件里注明）。
  - **不做**去极值/标准化/中性化——由框架 `clean_alpha` 统一处理。

### 4.2 `calculate_factor.py` 流水线（`run.py` → `run_backtest`）

1. 按配置区间 `[start,end]` 逐日 `gen_alpha`（此阶段**不打印**）。
2. `clean_alpha(...)`：按日截面，转成 `pd.Series(index=code)` 交给 uqer：
   `winsorize → (可选) neutralize → standardize`；`progress=True` 时**每条截面清洗完成后立即打印“日期 + 该日清洗后向量”**（所以逐行输出发生在标准化之后，不会“先打印原始值再卡住”）。
   - `neutralize=True` 需联网 + 通联风险模型权限，且截面需 ≥11 只，默认关闭。
3. `evaluate_factor`：打印 RankIC mean/std/ICIR、IC 衰减、多空、覆盖率、头组换手、分组单调性、G1..G10 分层年化、逐年表现。
4. `save_alpha` → `alpha/<模块名>.h5`（`key='alpha'`，宽表 index=日期 columns=代码）。
   - 口径：`alpha[di]` 使用 `≤di-1` 信息；评价收益 `ret[di]=close[di]/close[di-1]-1`。

### 4.3 `backtest.py`（分组回测，手动运行）

- 读 `alpha/<名>.h5` + 全行情，按 `forward_return(buy_lag=1)` 对齐收益（`di` 信号在 `di+1` 成交）。
- **交互选组**：运行后终端列出 `G1..G10` 年化/Sharpe/超额，**输入组号**回测该组（只画所选组，不画多空）。非交互环境默认 `G10`。
- **基准**：默认 `000300`（沪深300），输出超额/跟踪误差/信息比率/beta/alpha 及基准自身指标；`--benchmark 000905` 换、`--no-benchmark` 关。
- 命名四处一致：`pv/<名>.py`、`config_<名>.xml`、`alpha/<名>.h5`、`--<名>`。

---

## 5. 角色工作流

### 5.1 协调者（在 `main` 上）— 你大概率是这个

职责：把任务**发出去**、监督、验收、跨分支同步。**不要自己埋头读 Excel/写因子**。

1. **写任务书**：在 `requests/req_<N>.md` 写清目标、产出、边界、允许阅读、完成回报格式（模板见 §5.3 与历史 `req_002.md` / `req_004.md`）。
2. **派发子智能体**：`general-purpose` 类型，任务书里必须强调：只在既有分支做、不新建分支、不碰框架源码、缺数只写一句话到下一个 `req_*.md`。
3. **验收清单**（必做）：
   - `git log --oneline -3 <分支>` 确认提交存在、范围合理；
   - `git show --stat <commit>` 核对文件清单；
   - `ls -la alpha/*.h5` 文件大小（约 40,613,880 字节）；
   - 读 h5 校验 shape（应为 `(970, 5224)`）；
   - 抽查 1–2 个因子 `.py`：无未来函数、缺失保持 NaN、口径调整已写明；
   - 确认分支数未增加（`git branch`）。
4. **同步数据链路**（§6），并保持 `main` 干净。

### 5.2 数据维护（`exp/data-maint-01`）

目标：把 `requests/req_*.md` 的字段需求落成 `BaseData` 可用的真实数据。要点（详见 `DATA_WORKFLOW.md`）：

1. 读需求 → 2. 查 `data/api_catalog.json` 与 `data/account_permissions.json` 定接口/权限 → 3. **小样本有界下载验证** → 4. 对齐规范网格（merge/reindex，不按行号硬拼）→ 5. 落盘长表 parquet → 6. 在 `base_data.py` 加/扩 getter → 7. 更新 `data_interface.md` → 8. 写 `requests/res_<N>.md` 回执。
- **禁止合成数据**；取不到真实数据就写阻塞，不得用随机数/价格反推/占位顶替。
- uqer 常见坑：`getResRrRatingStat` 单批 100k 行**截断**（按 ~40 代码子批重下）；指数 ticker 为 **6 位纯数字无后缀**；`market/getMktEqud` 按交易日批量取且只认真实字段名。

### 5.3 因子研究（`exp/factor-research-01`）

只读 `FACTOR_WORKFLOW.md` + `data_interface.md`。要点：

1. 认领 `因子数据接口查询与权限核对.xlsx` / `req_*.md`，逐条复现因子。
2. 每个因子：`pv/<名>.py`（`Factor` 类）+ `config_<名>.xml`（`factor/module=pv.<名>`）。
3. 运行：`python run.pyc config_<名>.xml > run_<名>.log 2>&1`，确认落盘 `alpha/<名>.h5` 并看日志末尾评价。
4. 缺字段：**只写一句话**到 `requests/req_<N>.md`（`需要字段：xxx（口径），用于 xxx 因子。`），然后停，不自造数。
5. 边界：尽量忠实原始逻辑；因数据可得性做的调整**必须写在该 `.py` 文件头**；注释复杂语法；缺失保持 NaN。
6. 完成后只提交 `pv/*.py` 与 `config_*.xml`（`alpha/*.h5`、`*.log` 被忽略）。

---

## 6. 跨分支同步 SOP（核心）

数据分支更新了取数代码/文档后，按 **数据分支 → main → 因子分支** 逐级同步（**不要整分支 merge**）。

### 6.1 数据分支 → main

```bash
git switch exp/data-maint-01
# 确认改动已提交
git switch main
git checkout exp/data-maint-01 -- base_data.py data_interface.md
git add base_data.py data_interface.md
git commit -m "data: 合并数据侧新增接口（保留 get_index_data）"
```

> ⚠️ 合并 `base_data.py` 时**务必保留 `main` 原有的 `get_index_data` 及 `index_dates/index_codes`**（data 分支可能早于该功能，直接覆盖会丢）。`data_interface.md` 同理要保留“指数行情”章节。

### 6.2 main → 因子分支（重编译 `.pyc`）

```bash
git switch exp/factor-research-01
git checkout main -- base_data.py data_interface.md FACTOR_WORKFLOW.md

# 重新编译（让 .pyc 与最新源码一致）
python -m py_compile base_data.py

# 用 .pyc 替换源码，保持“能运行但读不到源码”
cp __pycache__/base_data.cpython-*.pyc base_data.pyc   # 文件名随 Python 版本（如 cpython-310）
git rm -f base_data.py
git add -f base_data.pyc
git add data_interface.md FACTOR_WORKFLOW.md
git commit -m "data: 同步数据侧接口与指数行情到因子分支"
git switch main   # 协调者回到 main
```

> 若同时更新了 `calculate_factor.py`/`backtest.py`/`run.py`，逐个按同样方式重编译为 `.pyc`。
> 校验：`python -c "import base_data; ..."`（源码已 `git rm`，能 import 说明 `.pyc` 生效）。

### 6.3 检查

```bash
git log --oneline -3
git status -sb            # 应为干净
git ls-files | grep -E 'pyc|md'
```

---

## 7. 信箱协议（跨角色唯一通信通道）

- **需求** `requests/req_<N>.md`：一句话一个字段需求，格式固定：
  `需要字段：<字段>（口径/频率），用于 <因子> 因子。`
  不写研究计划、不写后续步骤、不写“打算怎么做”。
- **回执** `requests/res_<N>.md`：结论、落盘路径、口径/单位、覆盖率、对齐结果、阻塞项。
- 信箱被 `.gitignore` 忽略，**跨分支共享**，无需同步。序号递增，不覆盖历史。

---

## 8. 常见坑与开发经验

1. **`.pyc` 忘记重编译**：改源码后因子分支仍跑旧逻辑。同步后必重编译并替换 `.pyc`（`.pyc` 被忽略，提交要 `git add -f`）。
2. **别整分支 merge**：三条分支布局不同，merge 会把“删除”当变更应用，误删文件。只做 `git checkout <分支> -- <文件>`。
3. **共享文件无需同步**：`data/*.parquet`、`alpha/*.h5`、`requests/`、`.env` 是未跟踪文件，切分支不变。
4. **token 泄露**：`data/.env` 永不入库、永不打印。
5. **uqer 100k 截断**：`getResRrRatingStat` 单批满 100,000 行会被截断，按 ~40 代码子批重下再合并。
6. **指数 ticker**：6 位纯数字、**不带 `.XSHG` 后缀**，否则返回 0 行。
7. **`get_index_data` 与个股面板分离**：返回 `DataFrame`，只写 `index_dates/index_codes`，不要覆盖 `dates/codes`。
8. **`run.pyc` 逐行输出**：清洗阶段按日打印**标准化后**的向量；整段输出很长，务必重定向到 `.log` 再看末尾评价。
9. **D-MOM / 增强 D-MOM 暖机**：需 ≥252 个交易日训练，2020 年无值，评价区间从 2021 起（N≈727），属预期内。
10. **`neutralize=True` 需联网 + 通联风险模型权限**，且截面 ≥11 只；默认关闭。
11. **编辑工具报“文件被外部修改/未读取”，重试仍失败时**：改用一次性小脚本做精确字符串替换，跑完立即删除脚本（本项目已多次遇到，绕开工具状态问题）。
12. **后台长任务**：用后台运行 + 日志重定向；`.log` 被忽略，不会污染提交。
13. **提交纪律**：仅在协调流程需要时提交（如跨分支同步、任务产物）；提交前先 `git status -sb` 确认没有混入无关文件。

---

## 9. 命令速查

```bash
# —— 运行因子评价 + 落盘 ——（因子分支框架为 .pyc，main 为源码 .py）
python run.pyc config_<名>.xml > run_<名>.log 2>&1     # 因子分支 exp/factor-research-01
python run.py  config_<名>.xml                          # main

# —— 分组回测（交互选组，默认基准 000300）——（因子分支用 backtest.pyc，main 用 backtest.py）
python backtest.pyc --<名> [--no-plot] [--benchmark 000905] [--no-benchmark]
python backtest.py  --<名> [--no-plot]                  # main

# —— 重编译 .pyc ——
python -m py_compile base_data.py
cp __pycache__/base_data.cpython-*.pyc base_data.pyc   # 文件名随 Python 版本（如 cpython-310）

# —— 分支与同步 ——
git branch --show-current
git status -sb
git log --oneline -5
git switch <分支>
git checkout <来源分支> -- <文件...>
git add -f <被忽略的.pyc>
git commit -m "type(scope): message"
```

---

## 10. 当前状态快照（截至 2026-12-07）

- **分支 tip（AGENTS.md 提交前）**：
  - `main` = `df307eb`（合并数据侧 5 个 getter 并保留 `get_index_data`）
  - `exp/data-maint-01` = `151ebf6`（新增风险模型/一致预期/分析师明细/覆盖数据）
  - `exp/factor-research-01` = `f2589a3`（复现剩余 10 个分析师/动量因子）
  - > 本文档会在三条分支各提交一次，因此实际 tip 在上述基础上各自 +1。
- **因子**：Excel 表 21 个因子**全部复现**，另有历史因子 `low_turnover`；`alpha/` 下共 22 个 `.h5`，每个约 40,613,880 字节、shape `(970, 5224)`。
  - 价格量类（首批 11）：`dri, dti, dmi_1, dmi_2, rev, maxret, mix, tdr, mix_2, mom_m, mom_s`
  - 分析师/方向动量类（第二批 10）：`cafr, afr, pafr, expectation_inertia, earnings_revision, abnormal_coverage, improved_rating, analyst_composite, d_mom, enhanced_d_mom`
  - 公共工具：`pv/_analyst_common.py`、`pv/_dmom_common.py`
- **表现较好**：D-MOM / 增强 D-MOM（RankIC≈0.046，ICIR≈0.35/0.37，14 年以上样本外从 2021 起）；AFR/PAFR/盈利修正分组单调性≈0.98–0.99。**改进评级**样本期短且缺 PE/PB/ROE，IC 为负，已在文件注明、未翻转方向。
- **数据**：`data/` 下 7 个 parquet（见 §3.3），全部真实优矿数据、与 `(1013,5224)` 网格对齐。
- **未决/注意**：`exp/*` 为独立未合并分支；无新分支需求。

---

## 11. 快速上手（新会话第一件事）

```bash
# 在项目根目录（本文件 AGENTS.md 所在目录）打开终端后执行
git branch --show-current          # 先确认在哪个分支
git status -sb                     # 确认干净
git log --oneline -5               # 看最近提交
```
- 若是**协调**：在 `main`，按 §5.1 发任务 + 验收 + §6 同步。
- 若是**数据维护**：`git switch exp/data-maint-01`，按 `DATA_WORKFLOW.md` + §5.2。
- 若是**因子研究**：`git switch exp/factor-research-01`，按 `FACTOR_WORKFLOW.md` + §5.3，只读那两份文档。

> 记住：**数据要真实、信号无未来、分支不 merge、改码必重编译、token 不外泄。**
