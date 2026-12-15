#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.1.3 视频/证据专项复跑：视频实测 + 正式证据校验 + 演练模式。

用法：
  python3 scripts/run_video_evidence_cases.py [--ffprobe /path/to/ffprobe]

产物：
  runs/video-evidence-cases/case1-360p/            同名 360P MP4 首检
  runs/video-evidence-cases/case2-720p-recheck/    720P 替换后复检
  runs/video-evidence-cases/case3-*/               正式模式缺证据
  runs/video-evidence-cases/case4-rehearsal/       显式演练
  runs/video-evidence-cases/command-log.json|txt   命令与退出码
  RESULTS-video-evidence.md                        实跑记录
  verification.json                                合并 video_evidence 段
"""
import argparse, hashlib, json, os, shutil, subprocess, sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
PY = sys.executable
TODAY = "2026-12-10"
HB = PKG / "samples" / "hbust-aiagent-2026"
if not (HB / "planner-manifest.json").is_file():
    print("Legacy regression fixture not included. See docs/TESTING.md.", file=sys.stderr)
    raise SystemExit(2)
WB = HB / "计划表-河北科技大学AI智能体与技能Skills开发应用大赛.xlsx"
MAN = HB / "planner-manifest.json"
PIPE = PKG / "scripts" / "run_pipeline.py"
RUNS = PKG / "runs" / "video-evidence-cases"
LOG, STEPS = [], []


def rel(p):
    try:
        return str(Path(p).resolve().relative_to(PKG))
    except Exception:
        return str(p)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def run(args, timeout=300):
    cmd = [PY] + [str(x) for x in args]
    p = subprocess.run(cmd, cwd=str(PKG), capture_output=True, text=True, timeout=timeout)
    shown = " ".join(cmd).replace(str(PKG) + "/", "").replace(PY, "python3")
    LOG.append({"cmd": shown, "rc": p.returncode,
                "stdout": (p.stdout or "").strip()[:2000],
                "stderr": (p.stderr or "").strip()[:1000]})
    return p.returncode, p.stdout or "", p.stderr or ""


def fresh(name):
    d = RUNS / name
    if d.exists():
        shutil.rmtree(d)
    return d


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def add(sid, item, expected, actual, status, evidence):
    STEPS.append({"id": sid, "item": item, "expected": expected, "actual": actual,
                  "status": status, "evidence": evidence})


def mat(mc, mid):
    return next((m for m in mc.get("materials", []) if m.get("material_id") == mid), {})


def pipeline(out_name, materials=None, manifest=MAN, rehearsal=False, extra=None):
    out = RUNS / out_name
    if out.exists():
        shutil.rmtree(out)
    args = [PIPE, "--workbook", rel(WB), "--project-id", "hbust-aiagent-2026",
            "--isolation", "real", "--out", rel(out), "--today", TODAY]
    if manifest is not None:
        args += ["--planner-manifest", rel(manifest)]
    if materials is not None:
        args += ["--materials-dir", rel(materials)]
    if FFPROBE:
        args += ["--ffprobe", FFPROBE]
    if rehearsal:
        args += ["--rehearsal"]
    if extra:
        args += extra
    rc, so, se = run(args)
    return rc, so, se, out


def parse_stdout_json(so):
    try:
        return json.loads(so.strip().splitlines()[-1])
    except Exception:
        return {}


def main():
    global FFPROBE
    ap = argparse.ArgumentParser()
    ap.add_argument("--ffprobe", default=os.environ.get("ZST_FFPROBE"))
    a = ap.parse_args()
    FFPROBE = a.ffprobe or shutil.which("ffprobe")
    if FFPROBE and not Path(FFPROBE).is_file():
        print(json.dumps({"fatal": "FFPROBE_NOT_FOUND", "path": FFPROBE}, ensure_ascii=False))
        sys.exit(2)
    RUNS.mkdir(parents=True, exist_ok=True)
    fixtures = RUNS / "fixtures"
    fixtures.mkdir(exist_ok=True)

    # ---------- 用例 1：同名 360P MP4 ----------
    rc1, so1, se1, o1 = pipeline("case1-360p", materials=PKG / "samples/video-check/360p")
    if rc1 == 0 and not FFPROBE:
        add("V-1", "同名 360P MP4：本地已匹配 + 视频参数不通过（分辨率）",
            "需要 ffprobe 实测", "未找到 ffprobe，未执行参数判定（流水线已按待确认运行）",
            "UNVERIFIED", "安装 ffmpeg/ffprobe 后重跑")
    elif rc1 == 0:
        s1 = load(o1 / "summary.json")
        mc1 = load(o1 / "mc-result.json")
        m2 = mat(mc1, "M-02")
        vc = m2.get("video_check", {})
        checks = {c["key"]: c for c in vc.get("checks", [])}
        md1 = (o1 / "pipeline-output.md").read_text(encoding="utf-8")
        ok = (mc1["summary"]["video_failed"] == ["M-02"] and m2.get("status") == "submitted"
              and m2.get("local_match") == "本地已匹配" and vc.get("status") == "failed"
              and checks.get("resolution", {}).get("ok") is False
              and "本地已匹配" in md1 and "视频参数不通过" in md1
              and "640×360" in md1 and "1280×720" in md1 and "补件建议" in md1)
        add("V-1", "同名 360P MP4：本地已匹配 + 视频参数不通过（分辨率）",
            "M-02 status=submitted、local_match=本地已匹配、video_check=failed、resolution.ok=False；报告含 640×360/1280×720",
            f"status={m2.get('status')}、local_match={m2.get('local_match')}、video={vc.get('status')}、"
            f"resolution.ok={checks.get('resolution', {}).get('ok')}、failed={mc1['summary']['video_failed']}",
            "PASS" if ok else "FAIL", "runs/video-evidence-cases/case1-360p/summary.json、pipeline-output.md")
    else:
        add("V-1", "同名 360P MP4：本地已匹配 + 视频参数不通过（分辨率）", "exit=0",
            f"exit={rc1}、stderr={se1[:160]}", "FAIL", "command-log")

    # ---------- 用例 2：720P 替换后复检 ----------
    first_hash = sha(o1 / "pipeline-output.md") if (o1 / "pipeline-output.md").exists() else ""
    rc2, so2, se2, o2 = pipeline("case2-720p-recheck", materials=PKG / "samples/video-check/720p")
    if rc2 == 0 and not FFPROBE:
        add("V-2", "720P MP4 替换后复检：视频参数通过，首检报告仍可查看",
            "需要 ffprobe 实测", "未找到 ffprobe，未执行参数判定（首检目录仍保留）",
            "UNVERIFIED", "安装 ffmpeg/ffprobe 后重跑")
    elif rc2 == 0:
        s2 = load(o2 / "summary.json")
        mc2 = load(o2 / "mc-result.json")
        m2b = mat(mc2, "M-02")
        vc2 = m2b.get("video_check", {})
        md2 = (o2 / "pipeline-output.md").read_text(encoding="utf-8")
        first_ok = ((o1 / "pipeline-output.md").exists()
                    and sha(o1 / "pipeline-output.md") == first_hash
                    and "视频参数不通过" in (o1 / "pipeline-output.md").read_text(encoding="utf-8"))
        ok = (mc2["summary"]["video_passed"] == ["M-02"] and mc2["summary"]["video_failed"] == []
              and mc2["summary"]["submitted"] == ["M-01", "M-02", "M-03"]
              and vc2.get("status") == "passed" and "视频参数通过" in md2
              and "1280×720" in md2 and first_ok)
        add("V-2", "720P MP4 替换后复检：视频参数通过，首检报告仍可查看",
            "M-02 video_check=passed、video_passed=[M-02]、submitted=[M-01,M-02,M-03]；首检报告存在且仍为不通过",
            f"video={vc2.get('status')}、passed={mc2['summary']['video_passed']}、"
            f"submitted={mc2['summary']['submitted']}、first_kept={first_ok}",
            "PASS" if ok else "FAIL", "runs/video-evidence-cases/case2-720p-recheck、case1-360p")
    else:
        add("V-2", "720P MP4 替换后复检：视频参数通过，首检报告仍可查看", "exit=0",
            f"exit={rc2}、stderr={se2[:160]}", "FAIL", "command-log")

    # ---------- 用例 3：正式模式省略/无效/空证据 ----------
    rc3, so3, se3, o3 = pipeline("case3a-no-manifest", materials=PKG / "samples/video-check/720p",
                                 manifest=None)
    j3 = parse_stdout_json(so3)
    ok3 = (rc3 == 6 and j3.get("fatal") == "PLANNER_MANIFEST_REQUIRED" and not o3.exists())
    add("V-3a", "正式模式省略证据清单：明确失败且不生成输出",
        "exit=6、fatal=PLANNER_MANIFEST_REQUIRED、out 不存在",
        f"exit={rc3}、fatal={j3.get('fatal')}、out_exists={o3.exists()}", "PASS" if ok3 else "FAIL",
        "runs/video-evidence-cases/case3a-no-manifest（应不存在）")

    bad_json = fixtures / "invalid.json"
    bad_json.write_text("{ this is not json", encoding="utf-8")
    rc3b, so3b, se3b, o3b = pipeline("case3b-bad-json", manifest=bad_json)
    j3b = parse_stdout_json(so3b)
    ok3b = (rc3b == 6 and j3b.get("fatal") == "PLANNER_MANIFEST_INVALID_JSON" and not o3b.exists())
    add("V-3b", "正式模式 JSON 无效：明确失败且不生成输出",
        "exit=6、fatal=PLANNER_MANIFEST_INVALID_JSON、out 不存在",
        f"exit={rc3b}、fatal={j3b.get('fatal')}、out_exists={o3b.exists()}", "PASS" if ok3b else "FAIL",
        "runs/video-evidence-cases/fixtures/invalid.json")

    empty = fixtures / "empty-evidence.json"
    empty.write_text(json.dumps({"competition": {"name": "空证据样例"},
                                 "sources": [{"source_id": "SRC-01", "ref": "x"}],
                                 "evidence": []}, ensure_ascii=False), encoding="utf-8")
    rc3c, so3c, se3c, o3c = pipeline("case3c-empty-evidence", manifest=empty)
    j3c = parse_stdout_json(so3c)
    ok3c = (rc3c == 6 and j3c.get("fatal") == "PLANNER_MANIFEST_EVIDENCE_EMPTY" and not o3c.exists())
    add("V-3c", "正式模式关键证据为空：明确失败且不生成输出",
        "exit=6、fatal=PLANNER_MANIFEST_EVIDENCE_EMPTY、out 不存在",
        f"exit={rc3c}、fatal={j3c.get('fatal')}、out_exists={o3c.exists()}", "PASS" if ok3c else "FAIL",
        "runs/video-evidence-cases/fixtures/empty-evidence.json")

    # ---------- 用例 4：显式演练模式 ----------
    rc4, so4, se4, o4 = pipeline("case4-rehearsal", manifest=None, rehearsal=True)
    if rc4 == 0:
        s4 = load(o4 / "summary.json")
        mc4 = load(o4 / "mc-result.json")
        md4 = (o4 / "pipeline-output.md").read_text(encoding="utf-8")
        mcm4 = (o4 / "mc-report.md").read_text(encoding="utf-8")
        nodes = s4.get("official_nodes", [])
        ok4 = (s4.get("mode") == "rehearsal" and s4.get("simulated") is True
               and s4.get("isolation") == "simulation"
               and s4.get("evidence_manifest", {}).get("path") == "builtin-demo"
               and len(nodes) > 0 and all(n.get("official") == "unknown" for n in nodes)
               and "演练模式" in md4 and "模拟" in md4 and "演练模式" in mcm4
               and mc4.get("mode") == "rehearsal" and mc4.get("simulated") is True)
        add("V-4", "显式演练模式：样例跑通、结果标记模拟、官方日期保持 unknown",
            "exit=0、mode=rehearsal、simulated=true、isolation=simulation、官方节点全 unknown、报告含演练/模拟",
            f"exit={rc4}、mode={s4.get('mode')}、simulated={s4.get('simulated')}、"
            f"isolation={s4.get('isolation')}、official_unknown={sum(1 for n in nodes if n.get('official') == 'unknown')}/{len(nodes)}",
            "PASS" if ok4 else "FAIL", "runs/video-evidence-cases/case4-rehearsal/summary.json、pipeline-output.md")
    else:
        add("V-4", "显式演练模式：样例跑通、结果标记模拟、官方日期保持 unknown", "exit=0",
            f"exit={rc4}、stderr={se4[:160]}", "FAIL", "command-log")

    # ---------- 汇总 ----------
    ok_all = all(x["status"] == "PASS" for x in STEPS)
    fp_ver = ""
    if FFPROBE:
        try:
            fp_ver = subprocess.run([FFPROBE, "-version"], capture_output=True, text=True,
                                    timeout=15).stdout.splitlines()[0]
        except Exception:
            fp_ver = FFPROBE
    lines = [f"# v1.1.3 视频实测与证据校验用例（{TODAY}）  总判定: {'PASS' if ok_all else 'FAIL'}", "",
             f"- Python: {sys.version.split()[0]}",
             f"- ffprobe: {fp_ver or '未找到（视频用例未验证）'}",
             f"- 工作目录: {PKG}", "",
             "| # | 用例 | 预期 | 实际 | 判定 | 证据 |", "|---|---|---|---|---|---|"]
    for x in STEPS:
        lines.append(f"| {x['id']} | {x['item']} | {x['expected']} | {x['actual']} | **{x['status']}** | {x['evidence']} |")
    lines += ["", "## 实跑命令与退出码", "", "```text"]
    for x in LOG:
        lines += [f"$ {x['cmd']}", f"[exit {x['rc']}]", x["stdout"][:800]]
        if x["stderr"]:
            lines += [f"[stderr] {x['stderr'][:400]}"]
        lines.append("")
    lines += ["```", "", "## 结论", ""]
    if ok_all:
        lines.append("- 六项断言全部通过；360P 首检报告保留，720P 复检通过；正式缺证据均 exit 6 且无输出；演练模式全链标记模拟。")
    else:
        lines.append("- 存在 FAIL/未验证项，见上表。")
    lines.append("- 视频结论只覆盖 ffprobe 可实测的时长/大小/分辨率/封装；匿名与签章仍为人工复核项。")

    (RUNS / "command-log.json").write_text(json.dumps(LOG, ensure_ascii=False, indent=1), encoding="utf-8")
    (RUNS / "command-log.txt").write_text("\n\n".join(
        f"$ {x['cmd']}\n[exit {x['rc']}]\n{x['stdout']}" + (f"\n[stderr] {x['stderr']}" if x["stderr"] else "")
        for x in LOG), encoding="utf-8")
    (PKG / "RESULTS-video-evidence.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    vpath = PKG / "verification.json"
    ver = load(vpath) if vpath.exists() else {}
    ver["video_evidence"] = {"date": TODAY, "overall": "PASS" if ok_all else "FAIL",
                             "ffprobe": fp_ver or None, "steps": STEPS}
    vpath.write_text(json.dumps(ver, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(lines))
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
