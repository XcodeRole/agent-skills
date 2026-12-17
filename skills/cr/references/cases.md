# CR 对照案例与输出范例

按当前疑点选读对应章节。以下调用关系只在各自场景成立，实际审查时先在目标代码里取证。

---

## 一、同形异判对照案例

### 1. 同一段判空：四条证据链 → 四种相反结论

```python
def retry_limit(cfg):
    n = cfg.get("retries")
    return 3 if n is None else n
```

| 查到的证据 | 结论 | 依据与处理 |
| --- | --- | --- |
| 外部配置允许缺键，但协议明确规定显式 `null` 必须报错；解析器直调此函数。 | **需要修复** | `{"retries": None}` 会绕过校验被静默转成 `3`。应区分缺键与显式 `None`，在边界拒绝后者，同时保留合法的 `0`。 |
| 内部私有函数，唯一入口已补齐缺键并校验为非负整数，中途无修改。 | **可简化** | 改为 `cfg["retries"]`，在意见中指明入口校验的具体文件与行号，并确认无插件/旧存档绕过。 |
| 本函数就是原始配置解析边界，协议约定缺键与 `null` 均回退 `3`，类型另有校验。 | **必须保留（不报）** | 同时保住了合法 `0`（改 `or 3` 会吞 `0`，改 `get("retries", 3)` 会放过显式 `None`）。 |
| 用户只贴了这 3 行，看不到调用方与配置入口。 | **待确认** | 只问一条：传入的是原始配置还是已校验补齐的对象，以及显式 `None` 应报错还是回退 `3`。 |

**静态类型收窄与显式 fail-fast 的保护对照（TypeScript `strictNullChecks`）：**

```ts
const handler = handlers.get(event.type);
if (!handler) {
  throw new Error(`unregistered event type: ${event.type}`);
}
return handler.run(event);
```

即使启动时已注册所有已知枚举，`Map.get` 的静态返回类型仍是 `Handler | undefined`。该判空既满足 `tsc` 类型收窄，又在漏注册时给出带事件名的清晰 fail-fast 报错；删掉会导致编译失败，改 `handler!` 会丢失诊断并违背类型安全。**必须保留，不报冗余。**

---

### 2. 同样捕获异常返空：宽泛吞错 vs 窄范围降级 vs 顶层隔离

假设本地覆盖文件可选：缺文件时沿用内置规则；文件损坏或字段缺失时必须报错停止加载。

```python
# 反面（GPT 高发）：宽泛吞错 + diff 新增测试 test_broken_json_returns_empty
def load_overrides(path):
    try:
        rows = json.loads(path.read_text())
        return [row["pattern"] for row in rows]
    except Exception as e:
        logger.warning("load overrides failed: %s", e)
        return []
```

- **结论：需要修复**。缺文件、JSON 损坏、缺 `pattern` 键（`KeyError`）都会返回 `[]`，调用方无法区分“无覆盖文件”和“配置损坏”，导致整份安全/过滤规则静默失效。日志不改变调用方行为，diff 自带的新单测也不构成既有契约，须一并指出。
- **最小改法**：只对读文件捕获 `FileNotFoundError` 返回 `[]`，让 `json.loads` 和键访问异常照常抛出；将新单测改为断言损坏文件抛出异常。

**何时属于合法捕获（必须保留）：**
- 窄范围捕获 `FileNotFoundError` 且有明确缺省契约；
- 或顶层批量作业调度器捕获单条任务异常，但同时满足：**记录到失败清单、释放该任务资源、不吞取消信号、最终汇总明确标明批处理部分失败**。

---

### 3. 下游打补丁掩盖上游缺陷 vs 臆测别名串字段

**场景 A（下游补丁掩盖上游破坏 → 需要修复，合并报告）：**
- diff 把 `fetch_user(uid)` 的超时处理从抛 `TimeoutError` 改成了 `return None`；
- 同 diff 在 `sync_billing()` 中加了 `if user is None: continue`；
- 搜全仓库发现兄弟调用方 `send_invoice()` 仍直接读 `user.email`。
- **判定**：不能只看 `sync_billing()` 就认可判空。根因是 `fetch_user()` 静默改变契约：一导致 `send_invoice()` 超时崩 `AttributeError`，二导致 `sync_billing()` 把超时误当不存在并推进进度丢单。合并为一条，要求恢复 `fetch_user()` 抛超时并移除下游补丁。

**场景 B（别名链串字段 → 需要修复；无来源多形态 → 可简化）：**

```python
def owner_id(row):
    return row.get("user_id") or row.get("userId") or row.get("id")
```

- 若订单支持匿名购买，`{"id": 81, "user_id": None}` 会把订单号 `81` 误当作用户 ID 写进积分表 → **需要修复**。
- 若全仓库仅在内部层流转且所有生产者都只产出 `user_id`（无旧存档/外部旧协议），`userId` 分支属臆测防御 → **可简化**；若确有历史旧档，须在最外层解码器收口并定义新旧键同时存在时的优先级。

---

### 4. 看似“更简洁”实则引入回归的伪等价改动

```python
# 原实现
if key in cache:
    return cache[key]
return load(key)
```

- 若建议改成 `return cache.get(key, load(key))`，Python 会先求值参数 `load(key)`，**命中缓存时也触发回源**；且若缓存存着合法的 `None`，`get` 语义也会分叉。**不可推荐此简化**。
- 同理，用提前 `return` 压平嵌套前，先核对函数尾部是否有统一清理、释放锁、打点或失败计数会被绕过。

---

### 5. 失败路径脏状态、对称路径漏改、强转与抽象边界

| 场景 | 关键证据 | 结论 |
| --- | --- | --- |
| 先 `cache.set(paid, True)` 再 `db.update(...)` | DB 超时抛错后缓存未回滚，后续读缓存把未付订单当已付。 | **需要修复**（先落库再写缓存，或失败清理缓存） |
| 非幂等扣款/写入被包进超时重试 | 提交已生效但响应丢失时，重试无业务幂等键或服务端未去重。 | **需要修复**（证明响应丢失可达 + 无去重，再用首次记录后抛超时的模拟测防重） |
| `encode_job` 新增 `priority` 和 `"PAUSED"` | 同模块 `decode_job` 未读 `priority`、状态白名单缺 `"PAUSED"`。 | **需要修复**（读写往返丢字段/拒合法态） |
| 前端写 `(resp as any).created_at ?? ""` | 后端已改名为 `createdAt`，界面静默隐藏时间。 | **需要修复**（改真实字段映射，不只删强转） |
| 单实现 `ExporterFactory` + 透传 `CsvWrapper` | 唯一调用点传常量 `"csv"`，非公共导出、无隔离/监控职责。 | **可简化**（直调 `export_csv`，指明删掉这两层） |
| 薄 `PaymentGatewayClient` 包装第三方 SDK | 把 SDK 异常转业务错误且供单测替换避免真实扣款。 | **必须保留（不报）**（依赖隔离边界） |

---

## 二、标准评审输出范例

实际审查时按以下结构与信息密度输出（无内容的栏目直接省略）：

```markdown
### 需要修复

1. **`src/rules/loader.py:42-49` (`load_overrides`)：宽泛捕获吞掉配置损坏与键缺失，规则会静默失效**
   - **触发条件**：覆盖文件 JSON 语法错误，或条目缺少 `pattern` 键。
   - **证据与影响**：`loader.py:46` 用 `except Exception` 兜住读文件与解析并返回 `[]`；调用方 `src/gateway/filter.py:88` 拿到 `[]` 后按“无覆盖规则”放行全部请求。本次 diff 新增的 `tests/test_loader.py:55` 断言损坏 JSON 返回 `[]`，属于替该兜底背书而非既有契约。
   - **最小改法**：仅对 `path.read_text()` 捕获 `FileNotFoundError` 返回 `[]`，其余异常照常抛出；将 `tests/test_loader.py:55` 改为断言抛出解析/键异常。
   - **验证方法**：构造缺 `pattern` 键的文件调用 `load_overrides()`，断言抛出 `KeyError`（放回旧实现时返回 `[]` 会立即失败）。

2. **`src/users/client.py:73` (`fetch_user`)：超时改返 `None` 破坏契约，兄弟调用方崩溃且同步任务漏单**
   - **触发条件**：下游用户服务请求超时。
   - **证据与影响**：本次改动把超时从抛 `TimeoutError` 改为 `return None`，仅在 `src/billing/sync.py:31` 加了 `if user is None: continue`（导致跳过记录仍推进进度）。另一调用方 `src/billing/invoice.py:64` 直接访问 `user.email`，超时时会抛 `AttributeError`。
   - **最小改法**：恢复 `fetch_user()` 抛出 `TimeoutError`，移除 `sync.py:31` 的下游补丁，交由既有调度重试处理。
   - **验证方法**：mock 下游抛超时，验证 `fetch_user()` 透传 `TimeoutError` 且 `sync_billing()` 不推进游标。

### 可简化

1. **`src/report/builder.py:104-109` (`_format_tags`)：删除全仓库无入口来源的 `str`/`None` 臆测分支**
   - **已有保证**：`_format_tags` 为私有函数且未导出；全仓库仅 `builder.py:41`、`builder.py:76` 两处调用，均传入已由 `ReportInput`（`models.py:29`）校验生成的 `list[str]`。
   - **最小改法**：将签名收窄为 `tags: list[str]`，删除 `if tags is None` 与 `if isinstance(tags, str)` 分支。
   - **等价说明**：所有可达调用不进入上述分支，删除后运行时与静态类型检查结果完全一致。

### 待确认

1. **`src/codec/order.py:19` (`decode_order`)：不确定历史存档是否仍含旧字段 `userId`**
   - **缺失证据**：当前仓库所有写入端仅生成 `user_id`，但未见历史存档样本或迁移完成记录。
   - **分支处理**：若仍需读取未迁移历史存档，保留 `userId` 解析并明确与 `user_id` 同时出现时的优先级；若全量数据已迁移且无外部旧客户端，可删除该分支。

### 审查范围与验证

- **范围与基线**：`git diff origin/main...HEAD`（5 个改动文件）及追踪到的 2 个关联调用方（`filter.py`、`invoice.py`）。
- **验证方式**：静态调用链追踪，未在本地运行测试套件；未覆盖历史存档数据格式核查。
```

### 反面示例（避免这样写）

- ❌ **空喊口号无证据**：“`builder.py` 防御式编程太重，建议精简判空。”（未指出哪一行、上游哪处保证成立、删后是否等价。）
- ❌ **误删类型收窄或 fail-fast**：“`handlers.get(type)` 后的 `if (!handler) throw` 多余，已知枚举都注册了，直接改 `handler!.run`。”（破坏类型安全并丢失报错上下文。）
- ❌ **越界夹带存量债**：“顺便看到同文件第 310 行旧函数 `legacy_export` 没做分页，建议重构。”（与本次变更无关，干扰决策。）
