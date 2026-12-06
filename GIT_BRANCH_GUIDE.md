# Git 分支管理指南

本项目用 **分支 + 文件级同步** 实现“数据维护”和“因子研究”两类角色的解耦。
本文记录分支的职责、当前状态、常用命令，以及数据更新后如何同步到因子研究分支。

---

## 一、分支职责

| 分支 | 角色 | 只保留的文件 | 说明 |
| --- | --- | --- | --- |
| `main` | 管理者 / 汇总 | 全部结构与文档 | 结构调整、流程与文档在此维护 |
| `exp/data-maint-01` | 数据维护 | `base_data.py`、`data_api_catalog.py`、`data/*.json`、`data_interface.md`、`DATA_WORKFLOW.md`、`refference/`、`README.md` | 负责把真实行情落成本地 parquet 并暴露给 `BaseData` |
| `exp/factor-research-01` | 因子研究 | `*.pyc`（base_data/calculate_factor/backtest/run）、`data_interface.md`、`FACTOR_WORKFLOW.md` | 看不到源码，只能通过 `BaseData` 取数、写 `pv/<因子>.py` |

- 实验永远在 `exp/*` 新分支进行，`main` 只做结构调整与汇总。
- 分支布局是**故意不同**的（各删各的源码/文档），因此**不要整分支 merge**，用文件级同步。

查看当前分支与全部实验分支：

```bash
git branch                 # 只看本地分支，* 为当前分支
git branch -a              # 含远程分支
git branch -vv             # 带最近提交与上游信息
git branch --show-current  # 只打印当前分支名
```

---

## 二、切换分支

```bash
git switch exp/data-maint-01       # 切到数据维护分支（推荐）
git switch main                    # 切回 main
git switch -c exp/factor-research-02   # 新建并切到新实验分支
```

- `git checkout <分支名>` 与 `git switch <分支名>` 等价，新版本推荐 `switch`。
- 切分支前先确认工作区干净：

```bash
git status -sb             # 查看改动（?? 未跟踪，M 已修改）
```

- 有未提交改动时，可先临时存起来：

```bash
git stash                  # 暂存当前改动
git stash pop              # 切回后恢复
```

---

## 三、关键：未跟踪/被忽略文件跨分支共享

以下文件被 `.gitignore` 忽略，**不属于任何分支**，物理上放在工作目录里，切换分支时不会变化，天然被所有分支共享：

```
data/.env                     # uqer token
data/*.parquet                # 本地行情（真实 A 股）
data/account_permissions.json # 账号权限快照
alpha/*.h5                    # 因子结果
requests/                     # 需求/回执信箱
```

因此：

- **数据落盘后无需在分支间“同步”**：`data/market_getMktEqud.parquet` 在哪个分支跑都读到同一份。
- **`requests/req_*.md`、`requests/res_*.md` 也天然共享**，这是两个角色唯一的通信通道。
- 真正需要同步的只有**被跟踪的代码/文档**（如 `base_data.py`、`data_interface.md`）。

---

## 四、数据更新 → 因子研究分支 的同步流程

数据维护分支更新了接口代码或文档后，按“数据分支 → main → 因子研究分支”逐级同步。
**不要直接 merge 整条分支。**

### 1. 数据分支 → main

```bash
git switch exp/data-maint-01
# 确认要同步的改动已提交
git switch main
git checkout exp/data-maint-01 -- base_data.py data_interface.md
git add base_data.py data_interface.md
git commit -m "feat(data): sync market interface to main"
```

> parquet 不进 git，同步的只是“取数代码 + 接口文档”。

### 2. main → 因子研究分支（并重编译 .pyc）

```bash
git switch exp/factor-research-01
git checkout main -- base_data.py data_interface.md FACTOR_WORKFLOW.md

# 重新编译，让 .pyc 与最新源码一致
C:/Users/86189/anaconda3/envs/quantStrategy/python.exe -c "import py_compile; py_compile.compile('base_data.py', doraise=True)"

# 用 .pyc 替换源码，保持“能运行但读不到源码”的隔离
cp __pycache__/base_data.cpython-310.pyc base_data.pyc
git rm -f base_data.py
git add -f base_data.pyc
git add data_interface.md FACTOR_WORKFLOW.md
git commit -m "chore(sync): update BaseData interface from main"
```

- `.pyc` 因被 `.gitignore` 忽略，必须 `git add -f` 强制加入。
- 若同时更新了 `calculate_factor.py` / `backtest.py` / `run.py`，按同样方式逐个重编译为 `.pyc`。

### 3. 一键检查同步结果

```bash
git log --oneline -3
git status -sb                 # 应为干净
git ls-files | grep -E 'pyc|md'   # 核对分支上文件清单
```

---

## 五、为什么不用 merge

三条分支的**文件布局不同**：

- 因子分支删掉了 `base_data.py` / `calculate_factor.py` 等源码，只留 `.pyc`；
- 数据分支删掉了因子运行时与 `pv/`；
- `main` 保留全量结构。

整分支 `git merge` 会把这些“删除”当成变更应用过来，导致另一分支的文件被误删。
所以统一用 **`git checkout <分支> -- <文件>` 做文件级同步**，只搬需要的那几个文件。

---

## 六、常用命令速查

```bash
# —— 查看 ——
git branch --show-current          # 当前分支名
git status -sb                     # 简洁状态
git log --oneline -10              # 最近 10 条提交
git diff --stat                    # 未暂存改动统计
git diff <分支A> <分支B> --stat     # 两分支差异
git branch --merged main           # 已并入 main 的分支（本项目的 exp/* 不会出现在这里）

# —— 切换 / 新建 ——
git switch <分支名>
git switch -c <新分支名>
git checkout <分支名>               # 等价写法

# —— 提交 ——
git add <文件>
git add -f <被忽略的文件>           # 如 .pyc
git commit -m "type(scope): message"

# —— 文件级同步 ——
git checkout <来源分支> -- <文件1> <文件2>

# —— 撤销 / 暂存 ——
git restore <文件>                  # 丢弃工作区改动
git restore --staged <文件>         # 取消暂存
git stash / git stash pop           # 临时存放与恢复

# —— cherry-pick 单个提交 ——
git switch main
git cherry-pick <commit>            # 把某个分支的提交摘到当前分支
```

---

## 七、常见坑

1. **切分支后 `data/*.parquet` 没变是正常的**：它是未跟踪文件，被所有分支共享。
2. **`.pyc` 忘记重编译**：源码更新后因子分支仍跑旧逻辑；同步 `base_data.py` 后必须重编译并替换 `.pyc`。
3. **直接 merge 整条分支**：会误删文件，务必用文件级 `git checkout --`。
4. **`.pyc` 提交失败**：被 `.gitignore` 忽略，需要 `git add -f`。
5. **token 泄露**：`data/.env` 永远不入库、不打印。
6. **分支上有未提交改动就切分支**：先用 `git status -sb` 检查，必要时 `git stash`。

---

## 八、当前分支状态（参考）

```text
main                    # 结构与文档汇总
exp/data-maint-01       # 数据维护实验分支
exp/factor-research-01  # 因子研究实验分支
```

`git branch --merged main` 只会列出 `main`，两条 `exp/*` 均为独立、未合并分支。
