---
name: work-directory
description: 管理用户指定的长期工作区。用于创建任务目录、整理散落资料、检查项目和兼容链接、维护目录索引，以及归档已完成任务。普通项目代码修改无需触发。
---

# 工作目录管家

先确定用户要整理的工作区根目录和操作范围。保留已有仓库路径、Git 关系与正在运行的任务。仅要求检查时保持只读。整理目录本身不授权删除数据、触发构建或发送消息。

## 确认现有约定

- 先看根目录已有的 `AGENTS.md` 和 `README.md`。找已有项目或任务时查 `docs/workspace-index.md`，整理顶层时查 `.workspace-layout.json`。以当前实际目录、用户要求和已有规则为准。
- 以下命令从本技能目录执行。`ROOT` 指向用户已确认的工作区绝对路径，不能仅凭当前目录猜测。脚本只用 Python 标准库，要求显式传入 `--root`。
- 如果工作区没有 `.workspace-layout.json`，脚本读取[通用配置模板](assets/workspace-layout.example.json)，不会自动写入配置。需要定制时，将模板另存为工作区根目录下的 `.workspace-layout.json`，保留用户已登记的例外。不要用模板覆盖现有配置。

## 检查与创建任务

```bash
python3 scripts/workspace.py --root "$ROOT" audit
```

检查顶层条目、登记的链接、共享 Python 环境和任务状态。默认只向终端输出 JSON。退出码 1 表示发现未分类条目、链接或环境登记问题。逐项核实，避免为了消除提示把所有条目加入白名单。

有持久产物时，先查同一任务是否已经存在。继续已有任务就复用原目录。新任务示例使用虚构主题 `sample-review`。

```bash
python3 scripts/workspace.py --root "$ROOT" new-task sample-review
```

主题使用小写字母、数字和连字符。日期默认取本机日期，可在主题后附加 `--date YYYY-MM-DD` 指定任务日期。脚本在 `tasks/YYYY-MM-DD-<topic>/` 中创建 `README.md`，拒绝覆盖已有目录。

填明目标、关联仓库、分支、工作路径、状态和下一步。代码修改放在对应仓库或 worktree，过程脚本、日志、证据和报告随任务保存。子目录按需创建，简单无产物操作无需建任务。

## 整理与迁移

1. 按真实关联归类，尽量保留原目录内部结构。`docs/` 放可复用说明和导航，历史资料放 `archive/`。按本地规则保留常用项目的顶层位置，其余项目可集中在 `projects/`。开发 worktree 可按 `worktree/<仓库名>/<完整分支名>/` 分组，同一分支复用已有目录。
2. 先核实主仓库、嵌套仓库和 linked worktree 的关系，检查未提交、未推送内容、运行进程、虚拟环境和路径引用。若影响命令入口，查实际加载的 shell 配置、PATH、别名和函数。不要打印整个环境或读取、复制凭据。
3. 为获准的移动记录旧路径、新路径和恢复方式。目标存在时不覆盖，不跟随导航链接重复搬迁。用 `git worktree move` 迁移 linked worktree。主仓库迁移后用 `git worktree repair` 核对并修复关联。不要直接搬动含活跃 worktree 的父目录。
4. 仅为仍有实际依赖的旧路径保留兼容链接并登记。历史报告提及旧路径时可保留路径对照。迁移后比对文件、Git HEAD、改动状态、worktree 登记和命令解析结果。
5. 优先复用 Python 环境。共享环境可放 `.venvs/<name>/`，项目环境可放仓库的 `.venv/`。目录整理不自动授权创建、重建、升级或删除环境。
6. 命令入口可集中放在工作区的 `bin/`。若获准调整 shell 配置，只修改相关路径，在新 shell 中验证命令解析，同时考虑现有终端仍沿用旧配置。调整长期规则时同步更新工作区文档。

## 归档与更新索引

任务状态取自任务 README 开头的 `status` 字段。支持 `active`、`blocked`、`done`、`unreviewed`。状态不明时保留原位。不凭名称、年龄、干净的 Git 状态或 `unreviewed` 判定可以删除。

任务确认结束后，在 README 写明 `status: done`、结论和复现入口。用户要求归档时，再核查运行依赖，移到 `archive/YYYY-MM/<原任务名>/`，更新受影响的链接与登记。脚本没有批量移动、归档或删除入口。

用户要求维护索引时，先检查 `docs/workspace-index.md` 有无手写内容。以下命令会重新生成该文件，保留手写资料后再执行。

```bash
python3 scripts/workspace.py --root "$ROOT" audit --write-index
```

报告实际移动的数量、保留项、验证结果和待核实事项。检查索引无需扫描整个磁盘、运行项目测试或启动后台清理。索引可能包含本机路径或任务名，对外分享前单独脱敏。

## 配置约定

- `managed_entries` 和 `preserved_entries` 是受管或保留的顶层名称。`pinned_projects`、`pinned_tasks` 按相对路径记录保留理由，顶层项目同时登记在 `preserved_entries` 中。
- `compatibility_links`、`project_links` 和 `bin_links` 从链接相对路径映射到工作区内的相对目标。`tool_links` 的目标使用本机绝对路径，只在本地配置。`relocated_paths` 保存历史路径对照。
- `python_environments` 按环境名登记。每项的 `path` 为 `.venvs/<name>`，`requirements` 为依赖快照的相对路径，`python` 和 `purpose` 记录版本及用途。
