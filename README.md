# 智赛通 · ZhiSaiTong

**让校园竞赛从一份通知变成可执行、可复核的参赛计划。**

![Version](https://img.shields.io/badge/version-1.1.3-2563eb) ![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB) ![License](https://img.shields.io/badge/license-MIT-blue) ![Status](https://img.shields.io/badge/status-release%20candidate-lightgrey)

[English](README.en.md) · [使用指南](docs/USAGE.md) · [测试指南](docs/TESTING.md) · [更新日志](CHANGELOG.md)

> 本工程为 v1.1.3 开源发布候选。作者署名与 MIT 许可证文本已确定；源码、冻结副本及素材的公开再分发权和赛事公开要求尚待核实。审核完成前仅供私有准备，不应公开发布。公开样例均为合成数据或参数测试素材，不是实际比赛通知。请勿将演练结果用于真实报名。

## 项目简介

智赛通是面向高校学生的 AI Agent Skill 与本地 Python 工具组合，将竞赛规则解读、资格核对、任务倒排和材料初检串联为一个工作流。它重点解决通知难读、截止日期混淆、材料漏交以及补交后难以追溯的问题。

| 模块 | 能力 | 实现 |
| --- | --- | --- |
| Competition Planner | 解读通知及附件、资格判断、提取证据、生成 Excel 计划表 | Agent 按 Skill 执行 |
| Task Manager | 任务依赖、关键路径、浮动、计划与延期风险 | Python 调度引擎 |
| Material Compliance | 缺件、文件格式、视频时长/大小/分辨率/封装、补交复检 | Python + 可选 ffprobe |

核心设计：正式与模拟数据隔离、证据不足保持待确认、冲突日期不自动升格、历史输出不覆盖、材料本地匹配不等于已向主办方提交。

## 工作原理

```mermaid
flowchart TD
    A[竞赛通知与用户资料] --> B[Competition Planner / Agent]
    B --> C[分析报告]
    B --> D[Excel 计划表 + planner-manifest.json]
    D --> E[run_pipeline.py]
    E --> F[Task Manager 排期与风险]
    G[本地材料目录] --> E
    E --> H[Material Compliance 初检 / 复检]
    F --> I[Markdown 报告 + JSON 结果]
    H --> I
```

Planner 依赖具备读取文档、理解通知和生成文件能力的宿主 Agent。本仓库的 Python CLI 从已有工作簿和 manifest 开始运行，不会独立调用大模型、自动解析任意 PDF 或替用户报名。

## 快速开始

环境：Python 3.9+、openpyxl；视频参数实测建议安装 FFmpeg 中的 `ffprobe`。没有 ffprobe 时视频检查会标为待确认。

在仓库根目录执行：

```bash
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows PowerShell（替代上一行）: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python scripts/check_public.py
```

运行一个完整的合成样例（不要用 real 模式）：

```bash
python scripts/run_pipeline.py --workbook "samples/newnotice-robo/计划表-机器人挑战赛.xlsx" --planner-manifest samples/newnotice-robo/planner-manifest.json --project-id public-demo --isolation simulation --materials-dir samples/newnotice-robo/materials --out runs/public-demo --today 2026-12-08
```

查看 `runs/public-demo/pipeline-output.md`、`mc-report.md` 与 `summary.json`。演练日期固定用于复现，重复执行请更换 `--out` 路径。

## 在 Agent 中使用

保留完整仓库结构，向支持 Agent Skills 和本地脚本执行的宿主提供 [`skills/zhisaitong/SKILL.md`](skills/zhisaitong/SKILL.md)。原工程包含千问办公插件描述 `.qwenwork-plugin/plugin.json`；具体安装入口以宿主为准，未验证所有第三方 Agent 的兼容性。不要仅复制 SKILL.md 而遗漏同仓库的 Python 引擎。

示例指令：

> 请读取我提供的竞赛通知和附件，根据我提供的学籍和个人参赛计划核对资格，生成带原文证据的竞赛分析、Excel 计划表和 planner-manifest.json；不确定事项单列，不自动报名。之后检查材料目录并输出待补清单。

## 正式运行与复检

将 Agent 生成的工作簿与证据 manifest 放在本地非公开目录。正式运行必须提供可校验的 manifest，并明确 `--isolation real`。具体参数、输出与复检方式见 [使用指南](docs/USAGE.md)。

## 仓库结构

```text
zhisaitong/
├── .github/                     CI、Issue 与 PR 模板
├── .qwenwork-plugin/plugin.json  千问办公插件元数据
├── skills/zhisaitong/SKILL.md    统一技能入口
├── reference-copies/            冻结的 Planner 与调度引擎
├── skills-snapshot/             材料检查引擎
├── adapters/                    ZST-JS/1.0.1 接口适配
├── scripts/                     联调、验收、打包、公开测试
├── samples/                     公开合成样例与测试素材
├── docs/                        使用、架构、验收和发布文档
├── requirements.txt             Python 依赖
└── MANIFEST-sha256.json          发布文件校验清单
```

## 测试与开发

运行 `python scripts/check_public.py` 验证公开样例和输出保护。历史 24 项回归、视频专项和 v1.1.3 修复回归脚本仍保留，但需要原始私有校赛夹具；公开候选包不含该数据，不能把公开 smoke test 当作全部历史回归已重新通过。详见 [测试指南](docs/TESTING.md)。

## 适用边界与隐私

- 资格及日期结论以真实比赛通知为准；证据结构校验不等于独立核实官方身份或通知真实性。
- 本地文件匹配不代表正式提交；匿名、签字盖章、内容质量需人工复核。
- 本工具不代报名、缴费、填写平台或上传材料。
- 不应提交真实学生资料、参赛材料、账号凭证或未授权通知到公开仓库。宿主 Agent 的数据处理方式需另行核实。

## 贡献、作者与许可证

欢迎通过 Issue 提交可复现的问题或建议，见 [CONTRIBUTING.md](CONTRIBUTING.md)；安全问题见 [SECURITY.md](SECURITY.md)。

作者及维护者：[0ljc0](https://github.com/0ljc0)。计划仓库：[0ljc0/zhisaitong](https://github.com/0ljc0/zhisaitong)（尚未核验是否已创建）。不公开联系邮箱。

选定 [MIT License](LICENSE)；许可证文本已填写署名，实际公开授权须以权利核验完成为前提，第三方内容仍受其原有许可约束。学术引用请参考 [CITATION.cff](CITATION.cff)。公开前按 [发布检查表](docs/RELEASE_CHECKLIST.md) 审核。第三方依赖及素材说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。本项目并非任何高校、竞赛主办方或 Agent 平台的官方产品。
