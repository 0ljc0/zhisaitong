# 视频参数复跑样例

- `360p/作品演示视频.mp4`：640×360、2.0 秒、约 21KB，用于验证「分辨率不达标」。
- `720p/作品演示视频.mp4`：1280×720、2.0 秒、约 38KB，用于验证补交后「视频参数通过」。
- `mov-renamed/作品演示视频.mp4`：实际为 QuickTime MOV（`major_brand=qt`），仅改后缀，用于验证封装不得误判为 MP4。
- `duration/2s.mp4|300s.mp4|480s.mp4|481s.mp4`：1280×720、时长分别为 2/300/480/481 秒，用于验证「时长 5 到 8 分钟」的 300–480 秒上下限（2 秒与 481 秒不通过，300/480 秒通过）。
- `duration/29s|30s|600s|601s.mp4`：验证「30 秒到 10 分钟」=30–600 秒的边界与区间外。
- `duration/59s|60s|90s|91s.mp4`：验证「1 分钟到 90 秒」=60–90 秒的边界与区间外。

两个目录同时放了占位的《智能体设计与应用说明书》PDF 与 `开发文件.zip`，便于复检时观察 M-01/M-03 保持已提交、仅 M-02 视频参数发生变化。

样例由 ffmpeg testsrc 生成，仅用于格式/参数检查，不含真实参赛内容：

```bash
ffmpeg -f lavfi -i testsrc=size=640x360:rate=10 -t 2 -pix_fmt yuv420p \
  -c:v libx264 -preset ultrafast -crf 32 -movflags +faststart -y 360p/作品演示视频.mp4
ffmpeg -f lavfi -i testsrc=size=1280x720:rate=10 -t 2 -pix_fmt yuv420p \
  -c:v libx264 -preset ultrafast -crf 32 -movflags +faststart -y 720p/作品演示视频.mp4
# 时长上下限样例（1fps 纯色画面，文件很小）
for d in 2 29 30 59 60 90 91 300 480 481 600 601; do
  ffmpeg -f lavfi -i color=c=gray:s=1280x720:r=1:d=$d -c:v libx264 \
    -preset ultrafast -pix_fmt yuv420p -movflags +faststart -y duration/${d}s.mp4
done
```
