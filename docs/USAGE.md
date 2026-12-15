# 使用指南 · 智赛通 v1.1.3

校园竞赛「规划 → 排期 → 材料合规」三模块套件。本版变更见 [1.1.3 变更记录](../CHANGELOG-20261211-v1.1.3-fixes.md)。

## 1. 环境与依赖

- Python ≥ 3.9
- `pip install openpyxl`（唯一必需第三方库）
- `ffprobe`（视频参数检查用；随 ffmpeg 安装，也可 `--ffprobe <路径>` 或环境变量 `ZST_FFPROBE` 指定）
- 缺少 ffprobe 不阻断运行：视频项显示「视频参数待确认」并说明原因，其余材料照常检查。

## 2. 正式运行

```bash
python3 scripts/run_pipeline.py \
  --workbook <计划表.xlsx> \
  --planner-manifest <planner-manifest.json> \
  --project-id <项目编号> \
  --isolation real \
  --materials-dir <材料目录> \
  --out runs/<新目录> \
  --today 2026-12-10 \
  --ffprobe /path/to/ffprobe
```

正式模式强制校验证据清单（结构和内部一致性校验，不等同于独立核实来源真实性）：

| 情况 | 错误码 | 退出码 | 输出 |
|---|---|---|---|
| 未提供 `--planner-manifest` | `PLANNER_MANIFEST_REQUIRED` | 6 | 不创建 `--out` |
| 文件不存在 | `PLANNER_MANIFEST_NOT_FOUND` | 6 | 不创建 `--out` |
| JSON 解析失败 | `PLANNER_MANIFEST_INVALID_JSON` | 6 | 不创建 `--out` |
| 缺 `competition.name` | `PLANNER_MANIFEST_INVALID_SCHEMA` | 6 | 不创建 `--out` |
| sources/evidence 关键字段为空 | `PLANNER_MANIFEST_EVIDENCE_EMPTY` | 6 | 不创建 `--out` |
| 内置演示占位标题用于正式运行 | `PLANNER_MANIFEST_PLACEHOLDER` | 6 | 不创建 `--out` |

`--out` 已存在仍为 `OUT_EXISTS` / exit 4；材料目录不存在仍为 `MATERIALS_DIR_NOT_FOUND` / exit 5。输入只读，所有写入只发生在本次新输出目录。

## 3. 演练模式

```bash
python3 scripts/run_pipeline.py \
  --workbook samples/newnotice-robo/计划表-机器人挑战赛.xlsx \
  --project-id rehearsal-demo --rehearsal \
  --out runs/rehearsal --today 2026-12-10
```

- 未给 `--planner-manifest` 时使用内置演示模板（`sources=1`、`evidence=0`）。
- `isolation` 强制为 `simulation`；`summary.json` / `mc-result.json` 标记 `mode=rehearsal`、`simulated=true`。
- `pipeline-output.md` 与 `mc-report.md` 首行标注「演练模式（模拟数据）」。
- 官方日期缺乏证据时保持 `unknown`，不会因演练而推断或确认。

登记表本身标记 `isolation=simulation` 时，即使省略 `--isolation`，也按模拟模式运行：`mode=simulation`、`simulated=true` 写入 `summary/tm/interop1/imported/env*/materials-manifest/mc-result`，两份报告标注「模拟模式（模拟数据）」，官方截止强制 `unknown`；显式 `--isolation real` 仍 exit 7 且不创建输出目录。

## 4. 视频参数检查

视频类材料在原有 `status` 之外新增（原字段与语义不变，兼容旧调用）：

- `local_match`：文件名+扩展名匹配时为「本地已匹配」；
- `video_check.status`：`passed / failed / pending / not_applicable`；
- `video_check.label`：「视频参数通过 / 不通过 / 待确认 / 不适用」；
- `video_check.requirements`：`container / max_duration_sec / max_size_mb / min_width / min_height`；
- `video_check.files[].measured`：宽×高、时长、大小、封装/编码；
- `video_check.files[].checks`：逐项要求值、实测值、是否通过；
- `video_check.files[].suggestion`：补件建议；
- `video_check.manual_review`：匿名/签章人工复核提示。

汇总新增 `video_passed / video_failed / video_pending / video_attention`。

判定规则：

| 情况 | 结论 |
|---|---|
| 已明确参数全部满足 | 视频参数通过 |
| 任一已明确参数不满足 | 视频参数不通过（列实测值、要求值、补件建议） |
| 缺 ffprobe / 文件不可解析 / 通知未明确某参数 | 视频参数待确认（写明原因） |
| 文件名或扩展名不匹配 | 不进入视频检查，沿用原 `missing / format_mismatch_pending` |

要求来源优先级：`planner-manifest.materials[].video_requirements`（显式登记）> 材料格式要求列 + 材料证据引文（文本解析）。历史私有回归夹具登记为：MP4、≤300 秒、≤1200MB、≥1280×720（720P）；其他比赛按各自通知登记/解析。文件大小按 1MB = 1024×1024 字节换算；分辨率按短边/长边双向比较，竖屏 720×1280 视为 720P 通过。

时长区间：`5 到 8 分钟`、`5-8 分钟`、`不少于 5 分钟且不超过 8 分钟` 均解析为 300–480 秒；混合单位分别换算：`30 秒到 10 分钟`=30–600 秒、`1 分钟到 90 秒`=60–90 秒。报告与 `checks[].required` 同时显示上下限；上限容差 0.05s，2 秒与 481 秒不通过，300/480 秒通过。换算后下限大于上限（如 `10 分钟到 30 秒`）→ `duration_rule_pending`，视频项待确认。样例见 `samples/video-check/duration/`。

## 5. 复检

保持 `--project-id`、`--workbook`、`--planner-manifest` 不变，只改 `--materials-dir` 与 `--out`：

```bash
python3 scripts/run_pipeline.py ... \
  --materials-dir /path/to/private-firstcheck \
  --out runs/video-360p --today 2026-12-10 --ffprobe /path/to/ffprobe

python3 scripts/run_pipeline.py ... \
  --materials-dir /path/to/private-recheck \
  --out runs/video-720p-recheck --today 2026-12-10 --ffprobe /path/to/ffprobe
```

首检目录只读保留；新旧 `mc-result.json` 可按 `material_id / status / sha256` 与 `video_check.status` 对比增量。

## 6. 输出文件

每次 `--out` 目录产出：

- `summary.json`：任务/风险/MC 汇总、`mode/rehearsal/simulated/isolation`、证据清单计数、官方节点状态；
- `pipeline-output.md`：人读主报告（模式横幅、§8 排期快照、§9 风险表、视频参数检查、材料明细）；
- `tm.json` / `imported.json`：Task Manager 数据；
- `interop1.json` / `env.json` / `env.head.json` / `env.full.json`：ZST-JS 信封链；
- `materials-manifest.json` / `mc-result.json` / `mc-report.md`：材料清单、检查结果与报告。

## 7. 复跑与验收

```bash
python3 scripts/run_acceptance.py          # 原 24 项回归
python3 scripts/run_video_evidence_cases.py --ffprobe /path/to/ffprobe
python3 scripts/run_fix_cases.py --ffprobe /path/to/ffprobe --zip /path/to/private-regression.zip
```

以上三条为历史完整回归，需另行恢复原始私有夹具；公开包请运行 `python scripts/check_public.py`。第三条命令的 `--zip` 指向含私有夹具的本地压缩包（不要上传），会先解压并运行 24 项回归及 6 项视频与证据专项，再执行 54 项修复验收。日志和结果报告在本地运行后生成。

## 8. 目录

```
skills/zhisaitong/SKILL.md              技能入口（v1.1.3）
skills-snapshot/material_checker.py     材料检查 v0.3.1（视频 ffprobe/时长区间）
scripts/run_pipeline.py                 联调入口（证据校验/演练/视频）
scripts/run_acceptance.py               原 24 项回归
scripts/run_video_evidence_cases.py     原 6 项视频/证据专项复跑
scripts/run_fix_cases.py                v1.1.3 修复复跑（32 项既有 + 22 项新增）
scripts/pack_zip.py                     Python zipfile 打包（UTF-8 标记）
adapters/zst_adapter_v101.py            ZST-JS/1.0.1 适配层
reference-copies/                       两个冻结 Skill 只读副本（未改）
samples/hbust-aiagent-2026/             历史私有回归夹具（公开包不含）
samples/video-check/360p|720p/          可复跑的真实 MP4 样例（2 秒测试画面）
samples/video-check/mov-renamed/        QuickTime MOV 改后缀 .mp4 的反例
samples/video-check/duration/           2/29/30/59/60/90/91/300/480/481/600/601 秒时长上下限样例（1280×720）
samples/newnotice-robo/                 合成回归样例
runs/                                   本地运行后生成的输出目录
```

## 9. 边界

- 正式报名、缴费、平台填报、材料上传仍由用户本人完成，工具零外部动作。
- 「已提交」是本地匹配状态，不代表已向主办方提交；「视频参数通过」仅代表已明确参数实测通过，不代表内容质量合规。
- 匿名信息、签字盖章不做自动识别，仅提示人工复核。
- 冻结件 `reference-copies/planner-SKILL.md`、`reference-copies/task_scheduler.py` 零修改，哈希见 `MANIFEST-sha256.json`。
