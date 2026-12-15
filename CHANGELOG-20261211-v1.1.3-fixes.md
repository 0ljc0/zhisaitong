# v1.1.3（2026-12-11）：官方截止事项/冲突、isolation 归一化、视频混合单位

基线：`zhisaitong-1.1.2.zip`。两个冻结 Skill（`reference-copies/planner-SKILL.md`、`reference-copies/task_scheduler.py`）零修改。

## 1. 官方截止证据串事项、冲突时仍确认
- `adapters/zst_adapter_v101.py`
  - 新增 `_topics_of`：按「报名 / 提交 / 答辩 / 评审 / 缴费 / 确认」主题组识别任务名与证据引文；两者都有主题但无交集 → `quote_topic_mismatch`。作品材料提交证据误挂报名任务时，即使日期相同也保持 `unknown`。
  - 新增 `_quote_candidate`：把单条引文解析为唯一候选（日期+可选时刻）；多日期/多年份/多时刻仍按原规则待确认。
  - 新增 `resolve_official_ex`：收集同一任务的全部适用证据；若候选日期/时刻不一致且无明确更正/作废说明 → `official_evidence_conflict(dates=...,evidence=...)`，无论 Excel 填哪天都不确认；日期一致（含一条只写日期）仍可确认。
  - 候选明细含 `evidence_id/source_id/source_ref/locator/quote/date/time`，写入 `official_nodes[].official_candidates`。
- `scripts/run_pipeline.py`
  - `summary.json` 的 `official_nodes` 增加 `candidates`。
  - `pipeline-output.md` 新增「官方截止证据候选（存在冲突，均未确认）」表，逐条列出候选日期、证据、来源、定位、引文。
- 结果：事项不同但日期相同 → `unknown`；11/29 与 11/30 并列冲突（Excel 11/29 或 11/30）→ `unknown`；日期一致 → `confirmed`。summary/imported/env.full/§9 全链一致。

## 2. 模拟标记受空格影响
- `scripts/run_pipeline.py`
  - `--isolation` 取消 argparse choices，新增 `normalize_isolation`：`strip()` + `lower()`；空值 → unknown；非空未知值 → `ISOLATION_INVALID` / exit 2，且不创建输出目录。
  - 登记表 `isolation` 使用同一口径；`simulation`、`simulation `、`SiMuLaTiOn` 均按 simulation 传播。
  - `isolation_requested` 记录归一化后的值。
- `skills-snapshot/material_checker.py`
  - `manifest`/`check`/`link` 共用 `normalize_isolation`；直接入口同样支持空白/大小写并拒绝非法值。
- 结果：三种写法省略 `--isolation` 时全链 `mode=simulation/simulated=true`，官方截止 unknown；`--isolation real` 仍 exit 7；非法值 exit 2 且无输出。

## 3. 视频时长区间混合单位
- `skills-snapshot/material_checker.py`
  - 区间解析改为上下限分别换算：`30 秒到 10 分钟`=30–600 秒，`1 分钟到 90 秒`=60–90 秒；保留 `5 到 8 分钟`/`不少于5且不超过8`。
  - 换算后 `min > max` → `duration_rule_pending=True`、`duration_rule_text`，`duration` 检查 `ok=None`，视频项 `pending` 并提示「规则待确认」。
  - `_dur_label`/`_req_label`/`checks[].required` 显示待确认区间。
- 新增样例：`samples/video-check/duration/{29,30,59,60,90,91,600,601}s.mp4`。
- 结果：30–600 秒对 29/30/300/600/601 秒分别 failed/passed/passed/passed/failed；60–90 秒对 59/60/90/91 分别 failed/passed/passed/failed；`10 分钟到 30 秒` → pending。

## 4. 验收
- 原 24 项回归、6 项专项仍 PASS。
- `scripts/run_fix_cases.py` 保留 32 项既有修复，新增 22 项：
  - F4-topic、F4-conflict-1129、F4-conflict-1130、F4-consistent（4）
  - F4-iso-space、F4-iso-case、F4-iso-cli-space、F4-iso-space-real、F4-iso-invalid-manifest、F4-iso-invalid-cli、F4-iso-mc（7）
  - F3-mixed-parse、F3-mixed-30-600-{29,30,300,600,601}、F3-mixed-60-90-{59,60,90,91}、F3-mixed-invalid（11）

## 修改文件清单
| 文件 | 类型 | 说明 |
|---|---|---|
| `adapters/zst_adapter_v101.py` | 修改 | 事项识别、候选解析、冲突检测、候选明细 |
| `scripts/run_pipeline.py` | 修改 | isolation 归一化/非法值、候选报告、summary candidates |
| `skills-snapshot/material_checker.py` | 修改 | isolation 归一化、混合单位换算、下限>上限待确认 |
| `scripts/run_fix_cases.py` | 修改 | 22 项新增验收与 fixtures |
| `scripts/run_video_evidence_cases.py` / `scripts/pack_zip.py` | 修改 | 版本号/打包示例 |
| `samples/video-check/duration/*.mp4` | 新增 | 29/30/59/60/90/91/600/601 秒样例 |
| `README.md` / `skills/zhisaitong/SKILL.md` / `.qwenwork-plugin/plugin.json` | 修改 | 版本与行为说明 |
| `ACCEPTANCE-RESULTS.md` / `RESULTS*.md` / `verification.json` / `MANIFEST-sha256.json` | 重新生成 | 实跑结果与哈希清单 |

> 冻结件零修改，哈希见 `MANIFEST-sha256.json` 与 `run_acceptance.py` 的 H0。
