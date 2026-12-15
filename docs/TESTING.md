# 测试与验收

## 公开测试（无需私有数据）

```bash
python -m pip install -r requirements.txt
python scripts/check_public.py
```

测试使用 `samples/newnotice-robo/` 的合成工作簿与 manifest、临时目录和参数测试视频，不修改原始样例，不提交测试输出。检查模拟隔离、任务和材料结果、缺件、历史目录保护、正式证据缺失、无效隔离、材料目录不存在及可选 ffprobe 实测。

CI 在 Ubuntu / Python 3.9 与 3.12 上执行公开测试（GitHub 尚未实际运行该 workflow）。

## 完整历史回归（仅本地）

保留原 v1.1.3 的三组回归脚本。它们依赖 `samples/hbust-aiagent-2026/` 中原始校赛通知和派生工作簿、manifest 及材料夹具。由于通知和派生数据包含联系人等信息且公开再分发权限未确认，本候选包不含该目录。缺夹具时脚本退出 2 并提示原因。

如有合法访问权限，可在**独立私有工作副本**恢复原目录并执行：

```bash
python scripts/run_acceptance.py
python scripts/run_video_evidence_cases.py --ffprobe /usr/bin/ffprobe
python scripts/run_fix_cases.py --ffprobe /usr/bin/ffprobe --zip /path/to/private-regression.zip
```

不要将私有夹具、真实报名资料或输出日志加入公开 Git 历史。完整回归结果与公开 smoke test 必须分别记录。历史验收结论见原变更记录，不代表本候选包所有测试重新通过。
