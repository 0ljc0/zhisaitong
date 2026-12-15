# 架构与数据约定

## 职责边界

Planner 由宿主 Agent 读取文件并生成报告、工作簿与证据 manifest；调度及材料检查由本地 Python 实现。`scripts/run_pipeline.py` 通过 `adapters/zst_adapter_v101.py` 将两个引擎连接为 ZST-JS/1.0.1 信封链。冻结 Planner V0.3.1 与 Task Manager V0.4.2.4 源码保持字节一致。

## 输入与输出

- 输入：工作簿、planner-manifest.json、可选本地材料目录、项目编号、日期、隔离模式。
- 证据：`sources` 保存来源及读取状态；`evidence` 保存定位和短引文；`node_annotations` 关联任务与证据；`materials` 可声明类型、格式与视频要求。
- 任务和材料使用稳定编号，前置任务引用已有任务编号。实际模板以合成样例和 Planner 说明为参考。
- 运行结果：`summary.json`、`pipeline-output.md`、`mc-result.json`、`mc-report.md`、任务数据及信封快照。

## 安全边界

真实和模拟项目隔离；不确定状态不得升格为已确认；证据校验不是独立验证来源真实性。输出目录存在时拒绝覆盖。宿主 Agent 读取的真实材料可能含个人信息，应自行管理权限和保留周期。
