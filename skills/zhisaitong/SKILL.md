---
name: zhisaitong
version: 1.1.3
description: 智赛通统一技能入口：校园竞赛「规划→排期→材料合规」三段式工作流。当用户提供校园竞赛通知、参赛计划表或报名/提交材料，希望解读竞赛规则与赛道要求、判断参赛资格、生成排期与倒排计划、检查材料缺件（含视频时长/大小/分辨率实测），或对补交后的材料做复检时使用。以 Competition Planner 产出分析报告与计划表，再由 scripts/run_pipeline.py 驱动 Task Manager 排期/风险计算与 Material Compliance 材料初检；正式运行强制校验 planner-manifest 证据清单，证据不足或日期歧义一律标「待确认」；视频按 ffprobe 实测并进入待处理清单，正式报名与材料提交由用户本人完成。
user-invocable: true
argument-hint: 提供竞赛通知/计划表/材料目录，说明要解读、排期、查缺件或复检
---

# 智赛通（ZhiSaiTong）· 三模块统一入口

本文档中的相对路径均以**插件根目录**为基准（即本文件上两级 `skills/zhisaitong/` → 根），命令一律在插件根目录下执行；插件根即智赛通验收工程目录。三个模块分工：

| 模块 | 版本/载体 | 职责 |
|---|---|---|
| Competition Planner | V0.3.1（`reference-copies/planner-SKILL.md`，冻结只读） | 读通知与附件 → 分析报告 + Excel 计划表 + planner-manifest.json |
| Task Manager | V0.4.2.4（`reference-copies/task_scheduler.py`，冻结只读） | 依赖检查、排期/浮动/缓冲、延期风险 |
| Material Compliance | v0.3.1（`skills-snapshot/material_checker.py`） | 材料清单装载、齐全性/格式初检、视频参数 ffprobe 实测、复检增量 |

联调入口：`scripts/run_pipeline.py`（ZST-JS/1.0.1 信封，适配器 `adapters/zst_adapter_v101.py`）。
运行环境：Python ≥ 3.9，必需依赖 `pip install openpyxl`；视频参数检查另需 `ffprobe`（随 ffmpeg 安装，或 `--ffprobe` / 环境变量 `ZST_FFPROBE` 指定）。缺少 ffprobe 时视频项显示「待确认」并说明原因，不影响其余材料检查。

v1.1.3 修复要点：官方截止按任务事项分别判断（作品提交证据不得挂到报名任务）；同一任务多条并列证据日期冲突且无更正/作废说明时保持待确认，报告列出候选来源/定位/引文；isolation 去首尾空白并统一大小写，非法非空值输入错误；视频时长区间上下限分别换算（30 秒到 10 分钟=30–600 秒，1 分钟到 90 秒=60–90 秒），下限>上限提示规则待确认。

## 模块一：Competition Planner（分析与计划）

1. 读取用户提供的竞赛通知（PDF/Word/Excel/网页链接/截图/粘贴文本）及全部附件，输出读取状态表。
2. 按八步工作流产出**五区块**分析报告：竞赛信息 / 参赛资格 / 报名材料 / 时间节点 / 风险提示，并生成：
   - **Excel 计划表**（如 `计划表-<竞赛名>.xlsx`），含 4 个工作表：材料清单、时间节点、任务与倒排、C-待确认；生成后必须重新打开校验 sheet 与表头；
   - **`planner-manifest.json`**：登记 `sources`（来源与官方性自述）、`evidence`（定位+短引文）、`materials` 显式类型与允许格式、`node_annotations` 等，`standard` 为 `zst-js/1.0.1/planner-manifest`。下游管道以此为唯一真实证据来源。
3. 铁律：**证据不足、来源非官方、日期写法有歧义时一律标「待确认」**（写入 C 登记），不虚构规则/日期/渠道，不代做报名提交等不可逆操作。
4. Planner 侧由 Agent 按冻结 SKILL 执行，公开包提供合成样例 `samples/newnotice-robo/`（合成通知、计划表、planner-manifest）；历史校赛夹具不随公开包分发。不得将合成样例作为实际报名证据。

## 模块二：排期 + 材料初检（scripts/run_pipeline.py）

一条命令串联「TM analyze/check → 构建信封 → interop 导入前官方校验 → 调度回写 → MC manifest/check/link → 汇总」：

```bash
python3 scripts/run_pipeline.py \
  --workbook <计划表.xlsx> \
  --planner-manifest <planner-manifest.json> \
  --project-id <项目编号> \
  --isolation real|simulation|unknown \
  [--materials-dir <用户材料目录>] \
  --out <本次运行的新输出目录> \
  [--today YYYY-MM-DD] [--task-refs refs.json] [--material-types material-types.json] \
  [--ffprobe <ffprobe路径>] [--rehearsal]
```

输入说明：
- `--workbook`：Planner 生成的计划表（Task Manager 读任务编号/前置/起止/负责人/进度）。
- `--planner-manifest`：Planner 的证据登记表。**正式运行必填**；缺失 → `PLANNER_MANIFEST_REQUIRED`、JSON 无效 → `PLANNER_MANIFEST_INVALID_JSON`、关键证据（sources/evidence 的 source_id/locator/quote）为空 → `PLANNER_MANIFEST_EVIDENCE_EMPTY`，均 **exit 6 且不创建输出目录**，不会生成成功报告。
- `--rehearsal`：显式演练模式。未提供 `--planner-manifest` 时使用内置演示模板；输出强制 `isolation=simulation`，`summary.json`/`mc-result.json` 标记 `mode=rehearsal`、`simulated=true`，报告首行标注「演练模式（模拟数据）」；官方日期缺乏证据时保持 `unknown`。正式结论不得引用演练输出。
- `--materials-dir`：可选。省略=生成「待提交清单」；目录存在=正常扫描比对；**显式传入不存在的目录 → 报 `MATERIALS_DIR_NOT_FOUND` 且 exit 5**，不会静默按空目录处理。
- `--material-types`（可选）：独立显式材料类型文件，优先级高于 planner-manifest 内登记。

硬性保护：`--out` 目录已存在时 **exit 4 拒绝运行**（`OUT_EXISTS`），绝不覆盖/清理历史结果——每次运行必须给新目录。

在哪里读取运行结果（均由本次 `--out` 目录产出，stdout 打印 `{ok, out, summary_file}`）：
- `summary.json`：快览——任务/冲突/风险条数、整体预测等级、MC 汇总、每个官方节点的 `official/reason/precision`；
- `pipeline-output.md`：人读主报告，含 **§8 排期快照**（基线/动态完工、逐任务 ES/EF/LS/LF/浮动）与 **§9 风险表**（官方节点标注「已确证(confirmed)」或「未知（保护）」）；
- `tm.json` / `imported.json`：Task Manager 项目数据（依赖检查、`due_is_official`，导入前校验会将其保护性降级）；
- `interop1.json` / `env.json` / `env.head.json` / `env.full.json`：ZST-JS 信封链。官方状态以信封严格校验为准，interop 只降不升：未确认节点被改 `unknown` 并标 `downgraded_by_pre_import_validation`；
- `materials-manifest.json` / `mc-result.json` / `mc-report.md`：材料清单与初检报告——状态流水线 `submitted / missing / format_mismatch_pending / generic_match_pending / process_item / confirm_pending`，缺项附对应通知引文，未归类文件单列 `unmatched_files`。
- 视频项在原状态之外新增：`local_match`（文件名+扩展名匹配时显示「本地已匹配」）、`video_check`（`passed/failed/pending/not_applicable`，对应「视频参数通过/不通过/待确认/不适用」）、`video_requirements`、逐文件 `measured`（宽×高、时长、大小、封装/编码）、`checks`（要求值/实测值/是否通过）、`suggestion`（补件建议）、`manual_review`（匿名/签章人工复核提示）。汇总新增 `video_passed/video_failed/video_pending/video_attention/action_required`；视频不通过并入 `missing_effective`，不会只凭 `submitted` 得出材料齐全。原有 `status` 字段保留，兼容既有调用。

历史完整回归（仅在本地恢复私有夹具后）：`python3 scripts/run_acceptance.py` → 预期 **24/24 PASS**，运行后生成 `RESULTS.md` 与 `verification.json`（完整实跑命令与退出码见 `runs/command-log.txt`）。
历史视频/证据专项复跑（同样需要私有夹具）：`python3 scripts/run_video_evidence_cases.py --ffprobe <路径>` → 运行后生成 `RESULTS-video-evidence.md` 与 `runs/video-evidence-cases/command-log.*`。

公开候选包可直接运行 `python scripts/check_public.py`，验证合成样例及保护机制；不代替完整历史回归。

## 模块三：补交复检

材料补齐后复检，**沿用同一项目编号、同一计划表与同一 planner-manifest**，只改材料目录和输出目录：

1. 保持 `--project-id`、`--workbook`、`--planner-manifest` 与首检完全一致；
2. `--materials-dir` 指向补交后的目录（用户本地补件目录）；
3. `--out` 给一个全新目录（如 `runs/<项目>-recheck-<序号>`），首检和复检使用不同的输出目录；
4. 增量结论由新旧两次 `mc-result.json` 按 `material_id / status / sha256(文件)` 对比得出（如首检 `format_mismatch_pending` 的 MP4 项补交 `.mp4` 后转 `submitted`）；视频项同时对比 `video_check.status` 与实测参数（如 360P → 720P 后 `failed → passed`）。逐轮结论追加进项目记录即可，不改写历史；首检目录只读保留。

## 边界（全模块共同）

- 正式报名、缴费、平台填报、材料上传提交一律由**用户本人**操作，本工具只输出操作指引与缺件清单，零外部动作。
- 输入文件只读；所有写入仅发生在本次 `--out` 新目录；两个冻结件（planner-SKILL.md、task_scheduler.py）零修改，哈希见 `MANIFEST-sha256.json`。
- `isolation`（real/simulation/unknown）随信封全链继承，真实与测试数据不得互串。
- 材料「已提交」仅代表本地文件存在且格式初检通过，不代表已经向主办方提交或内容合规；视频参数通过也只代表 ffprobe 实测的时长/大小/分辨率/封装符合通知明文要求，不代表内容质量。
- 匿名信息、签字盖章仍为人工复核项：视频报告只提示「需人工复核」，不做画面/字幕/口播识别或签章识别。
- 视频要求按各比赛通知登记：优先读 `planner-manifest.materials[].video_requirements`，未登记时从格式要求与材料证据引文解析；通知未写明的参数显示「待确认」，不按常识补全。
