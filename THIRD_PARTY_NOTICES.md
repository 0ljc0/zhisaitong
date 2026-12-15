# 第三方依赖与素材说明

作者 0ljc0 已选定 MIT 作为项目许可证；公开再分发权仍待核验。该许可证不改变第三方依赖和外部资料的许可，也不能替代原始权利人的授权。

| 项目 | 用途 | 来源及许可信息 |
| --- | --- | --- |
| openpyxl | Excel 读取和生成 | https://pypi.org/project/openpyxl/ （MIT；以实际安装版本许可为准） |
| et-xmlfile | openpyxl 间接依赖 | https://pypi.org/project/et-xmlfile/ （MIT；以实际安装版本许可为准） |
| FFmpeg / ffprobe | 可选外部视频参数检测程序 | https://ffmpeg.org/legal.html （通常 LGPL，构建选项可能涉及 GPL 或其他条件；本仓库不分发可执行文件） |
| GitHub Actions | CI 使用的外部 action | https://github.com/actions/checkout 与 https://github.com/actions/setup-python （各自许可证适用） |

- `reference-copies/` 为原项目冻结副本，发布者仍须确认其来源及许可。
- `samples/newnotice-robo/` 为合成回归样例；`samples/video-check/` 为原工程生成的测试视频与占位文件。应确认公开分发权，测试素材不代表真实参赛作品。
- 原始校赛通知及其派生计划、manifest、联系人信息不包含在公开候选包中。
- 千问办公、GitHub 及其他平台名称仅用于兼容性说明，不表示授权、合作或官方认可。
- 未对模型/AI 辅助生成内容作权利归属保证；由发布者审查后确定最终授权范围。
