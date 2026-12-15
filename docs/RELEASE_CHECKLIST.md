# 首次公开发布检查表

此文件是发布前核对清单，不代表已开源或已获得授权。

- [x] 作者署名及 GitHub 账号已确认：`0ljc0`（预定仓库名 `zhisaitong`）。不公开邮箱。
- [ ] 确认预定仓库实际创建情况及名称。
- [x] MIT 许可证已选定，LICENSE、两个 README、引用信息及插件作者字段已同步。此项不代表公开再分发权已核实。
- [ ] 确认所有自有代码、Skill 提示词、冻结副本、样例及 AI 辅助产物的公开再分发权，并核查竞赛是否允许在评审完成前公开源码。
- [ ] 检查第三方来源及依赖声明。原校赛通知和派生数据不公开。
- [ ] 执行 `python scripts/check_public.py`，必要时在私有副本执行完整历史回归。
- [ ] 执行 `python scripts/make_manifest.py` 重新计算发布哈希。
- [ ] 确认 `.gitignore` 生效，检查 `git status --short --untracked-files=all` 与 `git diff --cached`，确保没有个人资料、凭证、私有夹具、输出日志。
- [ ] 在 GitHub 建立空仓库（建议先 Private），上传后查看 CI 结果；确认授权及赛事要求后再转 Public 并创建 `v1.1.3` Release。

若已使用本包建立 Git 仓库，不要把私有原始包加入任何 commit。
