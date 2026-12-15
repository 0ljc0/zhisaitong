#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.1.3 修复复跑用例（保留 F1–F5 32 项，并追加本轮新增 22 项）。

用法：
  python3 scripts/run_fix_cases.py --ffprobe /path/to/ffprobe \
      --zip dist/zhisaitong-1.1.3.zip

覆盖：
  F1 ZIP 中文名 UTF-8 标记 + 解压后两套验收脚本可运行
  F2 ffprobe 显式 / ZST_FFPROBE / PATH / 全不可用（空 PATH，不受系统 ffprobe 影响）
  F3 MOV 改后缀、时长下限、1.7 秒上限、视频不通过进入待处理
  F4 下午 6 点、开放时间、无年份、未读取、simulation 隔离
  F5 剩余工期/实际日期、同名任务、材料通用词与同一文件多命中
  新增：截止事项/并列冲突/日期一致、isolation 空白/大小写/非法值、
        时长区间混合单位 30–600 与 60–90 秒（含边界/区间外/下限>上限）
"""
import argparse, json, os, shutil, subprocess, sys, zipfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
PY = sys.executable
TODAY = "2026-12-10"
HB = PKG / "samples" / "hbust-aiagent-2026"
if not (HB / "planner-manifest.json").is_file():
    print("Legacy regression fixture not included. See docs/TESTING.md.", file=sys.stderr)
    raise SystemExit(2)
BASE_WB = HB / "计划表-河北科技大学AI智能体与技能Skills开发应用大赛.xlsx"
BASE_MAN = HB / "planner-manifest.json"
PIPE = PKG / "scripts" / "run_pipeline.py"
ENGINE = PKG / "reference-copies" / "task_scheduler.py"
RUNS = PKG / "runs" / "fix-cases"
FIX = RUNS / "fixtures"
MAT = RUNS / "materials"
LOG, STEPS = [], []
FFPROBE = None


def rel(p):
    try:
        return str(Path(p).resolve().relative_to(PKG))
    except Exception:
        return str(p)


def run(args, timeout=300, env=None, cwd=None):
    cmd = [PY] + [str(x) for x in args]
    p = subprocess.run(cmd, cwd=str(cwd or PKG), capture_output=True, text=True,
                       timeout=timeout, env=env)
    shown = " ".join(cmd).replace(str(PKG) + "/", "").replace(PY, "python3")
    LOG.append({"cmd": shown, "rc": p.returncode,
                "stdout": (p.stdout or "").strip()[:2000],
                "stderr": (p.stderr or "").strip()[:1000]})
    return p.returncode, p.stdout or "", p.stderr or ""


def fresh(p):
    p = Path(p)
    if p.exists():
        shutil.rmtree(p)
    p.mkdir(parents=True)
    return p


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def add(sid, item, expected, actual, status, evidence):
    STEPS.append({"id": sid, "item": item, "expected": expected, "actual": actual,
                  "status": status, "evidence": evidence})


def mat(mc, mid):
    return next((m for m in mc.get("materials", []) if m.get("material_id") == mid), {})


def task(d, tid):
    return next((t for t in d.get("tasks", []) if t.get("id") == tid or t.get("task_id") == tid), {})


def node(nodes, prefix):
    return next((n for n in nodes if str(n.get("label", "")).startswith(prefix)), {})


def sim_marks(out):
    """检查模拟标记是否写入各级 JSON。"""
    files = {"summary": "summary.json", "tm": "tm.json", "interop1": "interop1.json",
             "imported": "imported.json", "env": "env.json", "env.head": "env.head.json",
             "env.full": "env.full.json", "materials-manifest": "materials-manifest.json",
             "mc-result": "mc-result.json"}
    marks = {}
    for key, fn in files.items():
        p = Path(out) / fn
        if not p.exists():
            marks[key] = False
            continue
        d = load(p)
        marks[key] = (d.get("simulated") is True and d.get("mode") == "simulation")
    return marks


def make_workbooks():
    import openpyxl
    FIX.mkdir(parents=True, exist_ok=True)

    def copy(name):
        dst = FIX / name
        shutil.copy(BASE_WB, dst)
        return dst, openpyxl.load_workbook(dst)

    # 剩余工期/实际日期
    dst, wb = copy("plan-remaining.xlsx")
    ws = wb["任务与倒排"]
    hdr = [c.value for c in ws[1]]
    cid = hdr.index("任务编号") + 1
    cprog = hdr.index("完成进度") + 1
    cstat = hdr.index("任务状态") + 1
    base_col = ws.max_column + 1
    for i, name in enumerate(["剩余工期", "实际开始", "实际完成"]):
        ws.cell(1, base_col + i, name)
    crem, cas, caf = base_col, base_col + 1, base_col + 2
    for r in range(2, ws.max_row + 1):
        tid = str(ws.cell(r, cid).value or "").strip()
        if tid == "T-04":
            ws.cell(r, crem).value = 31
            ws.cell(r, cas).value = "2026-11-23 09:00:00"
            ws.cell(r, cprog).value = 50
        if tid == "T-05":
            ws.cell(r, cas).value = "2026-12-01 09:00:00"
            ws.cell(r, caf).value = "2026-12-05 18:00:00"
            ws.cell(r, cprog).value = 100
            ws.cell(r, cstat).value = "已完成"
    wb.save(dst)

    # 同名任务
    dst, wb = copy("plan-duplicate.xlsx")
    ws = wb["任务与倒排"]
    for r in range(2, ws.max_row + 1):
        if str(ws.cell(r, 1).value or "").strip() == "T-12":
            ws.cell(r, 2).value = "完成平台报名信息填报（含“报名与选题”）"
    wb.save(dst)

    # 材料误匹配：M-01 改名 + 增加 M-07 报名表
    dst, wb = copy("plan-material-mismatch.xlsx")
    ws = wb["材料清单"]
    for r in range(2, ws.max_row + 1):
        if str(ws.cell(r, 1).value or "").strip() == "M-01":
            ws.cell(r, 2).value = "作品说明书"
    row = ws.max_row + 1
    for c, v in enumerate(["M-07", "报名表", "全部", "PDF 一份", "[测试] 报名表", "本人", "", "待办"], 1):
        ws.cell(row, c, v)
    wb.save(dst)

    # 时长下限 / 1.7 秒上限 / 5–8 分钟区间（两种写法）
    range_texts = [
        ("plan-range-a.xlsx", "MP4，时长 5 到 8 分钟，文件大小不超过1200M，分辨率720P及以上"),
        ("plan-range-b.xlsx", "MP4，时长不少于 5 分钟且不超过 8 分钟，文件大小不超过1200M，分辨率720P及以上"),
        ("plan-range-c.xlsx", "MP4，时长 30 秒到 10 分钟，文件大小不超过1200M，分辨率720P及以上"),
        ("plan-range-d.xlsx", "MP4，时长 1 分钟到 90 秒，文件大小不超过1200M，分辨率720P及以上"),
        ("plan-range-e.xlsx", "MP4，时长 10 分钟到 30 秒，文件大小不超过1200M，分辨率720P及以上"),
    ]
    for name, req in [("plan-min5.xlsx", "MP4，时长不少于5分钟"),
                      ("plan-max17.xlsx", "MP4，时长不超过1.7秒")] + range_texts:
        dst, wb = copy(name)
        ws = wb["材料清单"]
        for r in range(2, ws.max_row + 1):
            if str(ws.cell(r, 1).value or "").strip() == "M-02":
                ws.cell(r, 4).value = req
        wb.save(dst)

    # T-04 06:00 / 2026-11-23 / 2026-11-30
    for name, due in [("T04-0600.xlsx", "2026-11-29 06:00:00"),
                      ("T04-1123.xlsx", "2026-11-23 18:00:00"),
                      ("T04-1130.xlsx", "2026-11-30 18:00:00")]:
        shutil.copy(HB / "计划表-T04-1800.xlsx", FIX / name)
        wb = openpyxl.load_workbook(FIX / name)
        ws = wb["任务与倒排"]
        hdr = [c.value for c in ws[1]]
        cid, cd = hdr.index("任务编号") + 1, hdr.index("截止日期") + 1
        for r in range(2, ws.max_row + 1):
            if str(ws.cell(r, cid).value or "").strip() == "T-04":
                ws.cell(r, cd).value = due
        wb.save(FIX / name)


def make_manifests():
    base = load(BASE_MAN)

    def write(name, data):
        (FIX / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    for name in ("manifest-min5.json", "manifest-max17.json", "manifest-range.json"):
        d = json.loads(json.dumps(base, ensure_ascii=False))
        for m in d.get("materials", []):
            if m.get("material_id") == "M-02":
                m.pop("video_requirements", None)
                m.pop("video_requirement_basis", None)
        (d.get("materials_evidence") or {}).pop("M-02", None)
        write(name, d)

    d = json.loads(json.dumps(base, ensure_ascii=False))
    for e in d["evidence"]:
        if e.get("evidence_id") == "EV-18":
            e["quote"] = "参赛个人或团队于11月29日下午 6 点之前在大赛平台进行报名"
    write("manifest-pm6.json", d)

    d = json.loads(json.dumps(base, ensure_ascii=False))
    for e in d["evidence"]:
        if e.get("evidence_id") == "EV-18":
            e["quote"] = "报名开放时间：2026年11月23日"
    write("manifest-open.json", d)

    noyear = {"standard": "zst-js/1.0.1/planner-manifest",
              "competition": {"name": "无年份锚定测试"},
              "sources": [{"source_id": "S1", "kind": "user_file", "ref": "测试",
                           "self_declared_official": True, "read_status": {"range": "全文"}}],
              "evidence": [{"evidence_id": "E1", "source_id": "S1", "locator": "测试",
                            "quote": "11月29日之前"}],
              "node_annotations": {"T-04": {"evidence_refs": ["E1"]}}}
    write("manifest-noyear.json", noyear)

    d = json.loads(json.dumps(base, ensure_ascii=False))
    d["sources"][0]["read_status"] = "not_read"
    write("manifest-unread.json", d)

    # 来源没有读取记录（字段缺失，而非显式 not_read）→ 仍须待确认
    d = json.loads(json.dumps(base, ensure_ascii=False))
    for s in d["sources"]:
        s.pop("read_status", None)
    write("manifest-read-none.json", d)

    # 同一天的“校内宣讲举行”不是报名截止证据
    d = json.loads(json.dumps(base, ensure_ascii=False))
    for e in d["evidence"]:
        if e.get("evidence_id") == "EV-18":
            e["quote"] = "2026年11月29日校内宣讲举行"
    write("manifest-event.json", d)

    # “18 点半截止” → 18:30
    d = json.loads(json.dumps(base, ensure_ascii=False))
    for e in d["evidence"]:
        if e.get("evidence_id") == "EV-18":
            e["quote"] = "参赛个人或团队于11月29日18点半截止报名"
    write("manifest-half.json", d)

    # 作品材料提交证据误挂到报名任务（同一天，但事项不同）
    d = json.loads(json.dumps(base, ensure_ascii=False))
    for e in d["evidence"]:
        if e.get("evidence_id") == "EV-18":
            e["quote"] = "作品材料提交截止：2026年11月29日18:00"
    write("manifest-topic.json", d)

    def add_ev(d, eid, quote, locator):
        d["evidence"].append({"evidence_id": eid, "scope": "§3 时间节点",
                              "source_id": "SRC-01", "locator": locator, "quote": quote,
                              "reverified_in_text_layer": True, "verified_by": "fixture",
                              "verified_at": "2026-12-11"})

    # 同一报名任务两条并列证据：11/29 与 11/30，无更正/作废说明 → 冲突待确认
    d = json.loads(json.dumps(base, ensure_ascii=False))
    for e in d["evidence"]:
        if e.get("evidence_id") == "EV-18":
            e["quote"] = "报名截止：11月29日18:00"
    add_ev(d, "EV-40", "报名截止：11月30日18:00", "六、（一）")
    d["node_annotations"].setdefault("T-04", {})["evidence_refs"] = ["EV-18", "EV-40"]
    write("manifest-conflict.json", d)

    # 同一报名任务两条证据日期一致（一条只写日期）→ 可确认
    d = json.loads(json.dumps(base, ensure_ascii=False))
    for e in d["evidence"]:
        if e.get("evidence_id") == "EV-18":
            e["quote"] = "报名截止：11月29日18:00"
    add_ev(d, "EV-40", "报名截止：11月29日", "六、（一）")
    d["node_annotations"].setdefault("T-04", {})["evidence_refs"] = ["EV-18", "EV-40"]
    write("manifest-consistent.json", d)

    d = json.loads(json.dumps(base, ensure_ascii=False))
    d["isolation"] = "simulation"
    write("manifest-sim.json", d)

    # isolation 空白/大小写变体与非法值
    d = json.loads(json.dumps(base, ensure_ascii=False)); d["isolation"] = "simulation "
    write("manifest-sim-space.json", d)
    d = json.loads(json.dumps(base, ensure_ascii=False)); d["isolation"] = "SiMuLaTiOn"
    write("manifest-sim-case.json", d)
    d = json.loads(json.dumps(base, ensure_ascii=False)); d["isolation"] = "sim"
    write("manifest-iso-invalid.json", d)


def make_materials():
    d = fresh(MAT / "materials-ambiguous")
    (d / "作品报名说明.pdf").write_bytes(b"")
    d = fresh(MAT / "materials-multi-claim")
    (d / "作品说明书报名表.pdf").write_bytes(b"multi-claim")
    d = fresh(MAT / "materials-mov")
    shutil.copy(PKG / "samples/video-check/mov-renamed/作品演示视频.mp4", d / "作品演示视频.mp4")
    d = fresh(MAT / "materials-duration")
    shutil.copy(PKG / "samples/video-check/720p/作品演示视频.mp4", d / "作品演示视频.mp4")
    # 时长区间用例：2 / 300 / 480 / 481 秒，以及混合单位边界 29/30/59/60/90/91/600/601 秒
    for sec in (2, 29, 30, 59, 60, 90, 91, 300, 480, 481, 600, 601):
        d = fresh(MAT / f"materials-duration-{sec}")
        shutil.copy(PKG / f"samples/video-check/duration/{sec}s.mp4", d / "作品演示视频.mp4")


def pipeline(name, workbook, manifest=None, materials=None, isolation="real",
             ffprobe=None, env=None, rehearsal=False):
    out = RUNS / name
    if out.exists():
        shutil.rmtree(out)
    args = [PIPE, "--workbook", rel(workbook), "--project-id", f"fix-{name}",
            "--out", rel(out), "--today", TODAY]
    if isolation is not None:          # None = 省略 --isolation，验证默认隔离推断
        args += ["--isolation", isolation]
    if manifest is not None:
        args += ["--planner-manifest", rel(manifest)]
    if materials is not None:
        args += ["--materials-dir", rel(materials)]
    if ffprobe:
        args += ["--ffprobe", ffprobe]
    if rehearsal:
        args += ["--rehearsal"]
    rc, so, se = run(args, env=env)
    return rc, so, se, out


def parse_last_json(so):
    try:
        return json.loads(so.strip())
    except Exception:
        try:
            return json.loads(so.strip().splitlines()[-1])
        except Exception:
            return {}


def env_for(kind):
    e = os.environ.copy()
    e.pop("ZST_FFPROBE", None)
    if kind == "env":
        e["ZST_FFPROBE"] = FFPROBE
    elif kind == "path":
        e["PATH"] = str(Path(FFPROBE).parent) + os.pathsep + e.get("PATH", "")
    elif kind == "none":
        # 关键：用临时空目录作为子进程 PATH，避免系统安装的 ffprobe 让 F2-none 假阳性。
        empty = RUNS / "empty-path"
        if empty.exists():
            shutil.rmtree(empty)
        empty.mkdir(parents=True)
        e["PATH"] = str(empty)
    return e


def zip_case(zip_path):
    if not zip_path or not Path(zip_path).is_file():
        add("F1", "ZIP 中文名 UTF-8 + 解压后可跑", "提供最终 ZIP", "未提供/不存在 ZIP",
            "UNVERIFIED", "用 --zip 指定最终 ZIP 后重跑")
        return
    zpath = Path(zip_path).resolve()
    with zipfile.ZipFile(zpath) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        chinese = [i for i in infos if any(ord(c) > 127 for c in i.filename)]
        missing_flag = [i.filename for i in chinese if not (i.flag_bits & 0x800)]
        required = ["samples/hbust-aiagent-2026/计划表-河北科技大学AI智能体与技能Skills开发应用大赛.xlsx",
                    "samples/hbust-aiagent-2026/通知-河北科技大学首届AI智能体与技能Skills开发应用大赛.docx",
                    "samples/video-check/720p/作品演示视频.mp4",
                    "skills/zhisaitong/SKILL.md",
                    "scripts/run_acceptance.py",
                    "scripts/run_video_evidence_cases.py"]
        missing = [r for r in required
                   if not any(n == r or n.endswith("/" + r) for n in names)]
        extract = fresh(RUNS / "zip-extract")
        with zipfile.ZipFile(zpath) as z2:
            z2.extractall(extract)
        root = extract / "zhisaitong"
        if not root.is_dir():
            dirs = [p for p in extract.iterdir() if p.is_dir()]
            root = dirs[0] if dirs else extract
        ok_extract = all((root / r).exists() for r in required)
        rc1, _, se1 = run([root / "scripts/run_acceptance.py"], cwd=root, timeout=300,
                          env=os.environ.copy())
        rc2, _, se2 = run([root / "scripts/run_video_evidence_cases.py", "--ffprobe", FFPROBE],
                          cwd=root, timeout=300, env=os.environ.copy())
        ok = (not missing_flag and not missing and ok_extract and rc1 == 0 and rc2 == 0)
        add("F1", "ZIP 中文名 UTF-8 + 解压后可跑",
            "中文条目均带 0x800、关键中文文件存在、解压后 run_acceptance/run_video_evidence_cases 均 exit 0",
            f"中文条目={len(chinese)}、缺UTF8标记={len(missing_flag)}、缺文件={missing}、"
            f"解压存在={ok_extract}、acceptance={rc1}、video={rc2}",
            "PASS" if ok else "FAIL", f"{zpath.name}、runs/fix-cases/zip-extract")


def main():
    global FFPROBE
    ap = argparse.ArgumentParser()
    ap.add_argument("--ffprobe", default=os.environ.get("ZST_FFPROBE"))
    ap.add_argument("--zip")
    a = ap.parse_args()
    FFPROBE = a.ffprobe or shutil.which("ffprobe")
    if not FFPROBE or not Path(FFPROBE).is_file():
        print(json.dumps({"fatal": "FFPROBE_NOT_FOUND", "path": FFPROBE}, ensure_ascii=False))
        sys.exit(2)
    RUNS.mkdir(parents=True, exist_ok=True)
    make_workbooks()
    make_manifests()
    make_materials()

    # ---------- F1 ZIP ----------
    zip_case(a.zip)

    # ---------- F2 ffprobe 四种入口 ----------
    cases = [
        ("F2-explicit", "显式 --ffprobe", dict(ffprobe=FFPROBE, env=os.environ.copy())),
        ("F2-env", "仅 ZST_FFPROBE", dict(ffprobe=None, env=env_for("env"))),
        ("F2-path", "仅 PATH", dict(ffprobe=None, env=env_for("path"))),
        ("F2-none", "三者都不可用", dict(ffprobe=None, env=env_for("none"))),
    ]
    for cid, label, kw in cases:
        rc, so, se, out = pipeline(cid, BASE_WB, BASE_MAN, PKG / "samples/video-check/720p", **kw)
        if rc != 0:
            add(cid, label, "exit=0", f"exit={rc}、{se[:120]}", "FAIL", "command-log")
            continue
        mc = load(out / "mc-result.json")
        m2 = mat(mc, "M-02")
        vc = m2.get("video_check", {})
        env_note = ""
        if cid == "F2-none":
            e = kw["env"]
            path_empty = not os.listdir(e["PATH"])
            env_note = (f"、PATH={e['PATH']}(empty={path_empty})"
                        f"、ZST_FFPROBE_present={'ZST_FFPROBE' in e}"
                        f"、ffprobe_arg={kw['ffprobe']}")
            ok = (vc.get("status") == "pending" and "ffprobe" in (vc.get("reason") or "")
                  and mc["summary"]["video_pending"] == ["M-02"]
                  and path_empty and "ZST_FFPROBE" not in e and kw["ffprobe"] is None)
            expect = "video_check=pending、video_pending=[M-02]、原因含 ffprobe；PATH 为空目录、无 ZST_FFPROBE、无 --ffprobe"
        else:
            ok = (vc.get("status") == "passed" and mc["summary"]["video_passed"] == ["M-02"])
            expect = "video_check=passed、video_passed=[M-02]"
        add(cid, label, expect,
            f"status={vc.get('status')}、passed={mc['summary'].get('video_passed')}、"
            f"pending={mc['summary'].get('video_pending')}、reason={vc.get('reason')}{env_note}",
            "PASS" if ok else "FAIL", f"runs/fix-cases/{cid}/mc-result.json")

    # ---------- F3 视频合规 ----------
    rc, so, se, out = pipeline("F3-mov", BASE_WB, BASE_MAN, MAT / "materials-mov", ffprobe=FFPROBE)
    mc = load(out / "mc-result.json") if rc == 0 else {}
    m2 = mat(mc, "M-02")
    ck = {c["key"]: c for c in m2.get("video_check", {}).get("checks", [])}
    md = (out / "pipeline-output.md").read_text(encoding="utf-8") if (out / "pipeline-output.md").exists() else ""
    ok = (rc == 0 and m2.get("video_check", {}).get("status") == "failed"
          and ck.get("container", {}).get("ok") is False
          and "M-02" in mc.get("summary", {}).get("missing_effective", [])
          and "封装格式不达标" in md and "mov" in md)
    add("F3-mov", "QuickTime MOV 改后缀为 .mp4：封装不得通过",
        "container.ok=False、video_check=failed、missing_effective 含 M-02、报告含封装格式不达标/mov",
        f"container.ok={ck.get('container', {}).get('ok')}、video={m2.get('video_check', {}).get('status')}、"
        f"missing_effective={mc.get('summary', {}).get('missing_effective')}",
        "PASS" if ok else "FAIL", "runs/fix-cases/F3-mov/mc-result.json、pipeline-output.md")

    rc, so, se, out = pipeline("F3-min5", FIX / "plan-min5.xlsx", FIX / "manifest-min5.json",
                               MAT / "materials-duration", ffprobe=FFPROBE)
    mc = load(out / "mc-result.json") if rc == 0 else {}
    m2 = mat(mc, "M-02")
    ck = {c["key"]: c for c in m2.get("video_check", {}).get("checks", [])}
    md = (out / "pipeline-output.md").read_text(encoding="utf-8") if (out / "pipeline-output.md").exists() else ""
    ok = (rc == 0 and m2.get("video_check", {}).get("status") == "failed"
          and ck.get("duration", {}).get("ok") is False
          and "≥300" in ck.get("duration", {}).get("required", "")
          and "M-02" in mc.get("summary", {}).get("missing_effective", [])
          and "≥300" in md)
    add("F3-min5", "“时长不少于5分钟”按上限解析：2 秒视频不通过",
        "duration.required 含 ≥300、duration.ok=False、missing_effective 含 M-02",
        f"required={ck.get('duration', {}).get('required')}、ok={ck.get('duration', {}).get('ok')}、"
        f"video={m2.get('video_check', {}).get('status')}",
        "PASS" if ok else "FAIL", "runs/fix-cases/F3-min5/mc-result.json")

    rc, so, se, out = pipeline("F3-max17", FIX / "plan-max17.xlsx", FIX / "manifest-max17.json",
                               MAT / "materials-duration", ffprobe=FFPROBE)
    mc = load(out / "mc-result.json") if rc == 0 else {}
    m2 = mat(mc, "M-02")
    ck = {c["key"]: c for c in m2.get("video_check", {}).get("checks", [])}
    md = (out / "pipeline-output.md").read_text(encoding="utf-8") if (out / "pipeline-output.md").exists() else ""
    ok = (rc == 0 and m2.get("video_check", {}).get("status") == "failed"
          and ck.get("duration", {}).get("ok") is False
          and "1.7" in ck.get("duration", {}).get("required", "")
          and "1.7" in md and "≤2s" not in md
          and "M-02" in mc.get("summary", {}).get("missing_effective", []))
    add("F3-max17", "“时长不超过1.7秒”：2 秒视频不得因 0.5s 容差通过，报告保留 1.7",
        "duration.required 含 1.7、ok=False、报告含 1.7 且不显示 ≤2s、missing_effective 含 M-02",
        f"required={ck.get('duration', {}).get('required')}、ok={ck.get('duration', {}).get('ok')}、"
        f"report_has_1.7={'1.7' in md}、has_2s={'≤2s' in md}",
        "PASS" if ok else "FAIL", "runs/fix-cases/F3-max17/mc-result.json、pipeline-output.md")

    # ---------- F3b 时长区间 5–8 分钟（本轮新增） ----------
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "zst_mc", PKG / "skills-snapshot" / "material_checker.py")
    zst_mc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(zst_mc)
    parsed = [
        zst_mc.parse_video_requirements(
            "MP4，时长 5 到 8 分钟，文件大小不超过1200M，分辨率720P及以上"),
        zst_mc.parse_video_requirements(
            "MP4，时长不少于 5 分钟且不超过 8 分钟，文件大小不超过1200M，分辨率720P及以上"),
    ]
    ok_parse = all(p.get("min_duration_sec") == 300 and p.get("max_duration_sec") == 480
                   for p in parsed)
    add("F3-range-parse", "“5 到 8 分钟”与“不少于5分钟且不超过8分钟”均解析为 300–480 秒",
        "min_duration_sec=300、max_duration_sec=480（两种写法）",
        f"写法A={parsed[0].get('min_duration_sec')}–{parsed[0].get('max_duration_sec')}、"
        f"写法B={parsed[1].get('min_duration_sec')}–{parsed[1].get('max_duration_sec')}",
        "PASS" if ok_parse else "FAIL", "skills-snapshot/material_checker.py parse_video_requirements")

    for label, wb_name in (("a", "plan-range-a.xlsx"), ("b", "plan-range-b.xlsx")):
        for sec, want in ((2, "failed"), (300, "passed"), (480, "passed"), (481, "failed")):
            cid = f"F3-range-{label}-{sec}"
            rc, so, se, out = pipeline(cid, FIX / wb_name, FIX / "manifest-range.json",
                                       MAT / f"materials-duration-{sec}", ffprobe=FFPROBE)
            ok = False
            detail = f"exit={rc}"
            if rc == 0:
                mc = load(out / "mc-result.json")
                m2 = mat(mc, "M-02")
                vc = m2.get("video_check", {})
                ck = {c["key"]: c for c in vc.get("checks", [])}
                dur = ck.get("duration", {})
                md = (out / "pipeline-output.md").read_text(encoding="utf-8")
                ok = (vc.get("status") == want and dur.get("ok") is (want == "passed")
                      and "300" in (dur.get("required") or "")
                      and "480" in (dur.get("required") or "")
                      and "300–480s" in md
                      and (("M-02" in mc["summary"]["missing_effective"]) if want == "failed"
                           else ("M-02" in mc["summary"]["video_passed"])))
                detail = (f"video={vc.get('status')}、required={dur.get('required')}、"
                          f"measured={dur.get('measured')}、ok={dur.get('ok')}、"
                          f"report_has_range={'300–480s' in md}")
            add(cid, f"时长区间写法{label.upper()} + {sec} 秒视频",
                f"video_check={want}、duration.required 含 300 与 480、报告显示上下限",
                detail, "PASS" if ok else "FAIL",
                f"runs/fix-cases/{cid}/mc-result.json、pipeline-output.md")

    # ---------- F3c 混合单位时长区间（本轮新增） ----------
    parsed_mixed = [
        zst_mc.parse_video_requirements(
            "MP4，时长 30 秒到 10 分钟，文件大小不超过1200M，分辨率720P及以上"),
        zst_mc.parse_video_requirements(
            "MP4，时长 1 分钟到 90 秒，文件大小不超过1200M，分辨率720P及以上"),
        zst_mc.parse_video_requirements(
            "MP4，时长 10 分钟到 30 秒，文件大小不超过1200M，分辨率720P及以上"),
    ]
    ok_mixed_parse = (parsed_mixed[0].get("min_duration_sec") == 30
                      and parsed_mixed[0].get("max_duration_sec") == 600
                      and parsed_mixed[1].get("min_duration_sec") == 60
                      and parsed_mixed[1].get("max_duration_sec") == 90
                      and parsed_mixed[2].get("duration_rule_pending") is True)
    add("F3-mixed-parse", "混合单位区间分别换算上下限；下限>上限时规则待确认",
        "30 秒到 10 分钟=30–600；1 分钟到 90 秒=60–90；10 分钟到 30 秒→待确认",
        f"A={parsed_mixed[0].get('min_duration_sec')}–{parsed_mixed[0].get('max_duration_sec')}、"
        f"B={parsed_mixed[1].get('min_duration_sec')}–{parsed_mixed[1].get('max_duration_sec')}、"
        f"C_pending={parsed_mixed[2].get('duration_rule_pending')}、"
        f"C_note={parsed_mixed[2].get('notes')}",
        "PASS" if ok_mixed_parse else "FAIL", "skills-snapshot/material_checker.py parse_video_requirements")

    for cid, wb_name, sec, want in [
        ("F3-mixed-30-600-29", "plan-range-c.xlsx", 29, "failed"),
        ("F3-mixed-30-600-30", "plan-range-c.xlsx", 30, "passed"),
        ("F3-mixed-30-600-300", "plan-range-c.xlsx", 300, "passed"),
        ("F3-mixed-30-600-600", "plan-range-c.xlsx", 600, "passed"),
        ("F3-mixed-30-600-601", "plan-range-c.xlsx", 601, "failed"),
        ("F3-mixed-60-90-59", "plan-range-d.xlsx", 59, "failed"),
        ("F3-mixed-60-90-60", "plan-range-d.xlsx", 60, "passed"),
        ("F3-mixed-60-90-90", "plan-range-d.xlsx", 90, "passed"),
        ("F3-mixed-60-90-91", "plan-range-d.xlsx", 91, "failed"),
    ]:
        req = "30–600s" if "30-600" in cid else "60–90s"
        rc, so, se, out = pipeline(cid, FIX / wb_name, FIX / "manifest-range.json",
                                   MAT / f"materials-duration-{sec}", ffprobe=FFPROBE)
        ok = False
        detail = f"exit={rc}"
        if rc == 0:
            mc = load(out / "mc-result.json")
            m2 = mat(mc, "M-02")
            vc = m2.get("video_check", {})
            ck = {c["key"]: c for c in vc.get("checks", [])}
            dur = ck.get("duration", {})
            md = (out / "pipeline-output.md").read_text(encoding="utf-8")
            ok = (vc.get("status") == want and dur.get("ok") is (want == "passed")
                  and req in (dur.get("required") or "") and req in md
                  and (("M-02" in mc["summary"]["missing_effective"]) if want == "failed"
                       else ("M-02" in mc["summary"]["video_passed"])))
            detail = (f"video={vc.get('status')}、required={dur.get('required')}、"
                      f"measured={dur.get('measured')}、ok={dur.get('ok')}、report={req in md}")
        add(cid, f"混合单位区间 {req} + {sec} 秒视频",
            f"video_check={want}、duration.required 含 {req}、报告显示区间",
            detail, "PASS" if ok else "FAIL",
            f"runs/fix-cases/{cid}/mc-result.json、pipeline-output.md")

    rc, so, se, out = pipeline("F3-mixed-invalid", FIX / "plan-range-e.xlsx",
                               FIX / "manifest-range.json", MAT / "materials-duration-300",
                               ffprobe=FFPROBE)
    ok = False
    detail = f"exit={rc}"
    if rc == 0:
        mc = load(out / "mc-result.json")
        m2 = mat(mc, "M-02")
        vc = m2.get("video_check", {})
        ck = {c["key"]: c for c in vc.get("checks", [])}
        dur = ck.get("duration", {})
        md = (out / "pipeline-output.md").read_text(encoding="utf-8")
        ok = (vc.get("status") == "pending" and dur.get("ok") is None
              and "600–30s" in (dur.get("required") or "")
              and "待确认" in (dur.get("required") or "")
              and "下限大于上限" in (dur.get("reason") or "")
              and "600–30s" in md)
        detail = (f"video={vc.get('status')}、required={dur.get('required')}、"
                  f"ok={dur.get('ok')}、reason={dur.get('reason')}")
    add("F3-mixed-invalid", "换算后下限大于上限：提示规则待确认", 
        "video_check=pending、duration.ok=None、required 含 600–30s/待确认、reason 含下限大于上限",
        detail, "PASS" if ok else "FAIL",
        "runs/fix-cases/F3-mixed-invalid/mc-result.json、pipeline-output.md")

    # ---------- F4 官方截止/隔离 ----------
    def official(out):
        s = load(out / "summary.json")
        return node(s.get("official_nodes", []), "T-04")

    rc, so, se, out = pipeline("F4-pm6-1800", HB / "计划表-T04-1800.xlsx", FIX / "manifest-pm6.json")
    n = official(out) if rc == 0 else {}
    ok = rc == 0 and n.get("official") == "confirmed" and n.get("precision") == "minute"
    add("F4-pm6-18", "“下午 6 点”匹配 18:00", "T-04=confirmed/minute",
        f"official={n.get('official')}、precision={n.get('precision')}、reason={n.get('reason')}",
        "PASS" if ok else "FAIL", "runs/fix-cases/F4-pm6-1800/summary.json")

    rc, so, se, out = pipeline("F4-pm6-0600", FIX / "T04-0600.xlsx", FIX / "manifest-pm6.json")
    n = official(out) if rc == 0 else {}
    ok = rc == 0 and n.get("official") == "unknown" and "due_time_mismatch" in (n.get("reason") or "")
    add("F4-pm6-06", "“下午 6 点”不得确认 06:00", "T-04=unknown、reason 含 due_time_mismatch(notice=(18, 0),task=(6, 0))",
        f"official={n.get('official')}、reason={n.get('reason')}", "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-pm6-0600/summary.json")

    rc, so, se, out = pipeline("F4-open", FIX / "T04-1123.xlsx", FIX / "manifest-open.json")
    n = official(out) if rc == 0 else {}
    ok = rc == 0 and n.get("official") == "unknown" and "quote_not_deadline" in (n.get("reason") or "")
    add("F4-open", "报名开放时间不能作为报名截止证据", "T-04=unknown、reason 含 quote_not_deadline",
        f"official={n.get('official')}、reason={n.get('reason')}", "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-open/summary.json")

    rc, so, se, out = pipeline("F4-noyear", HB / "计划表-T04-1800.xlsx", FIX / "manifest-noyear.json")
    n = official(out) if rc == 0 else {}
    ok = rc == 0 and n.get("official") == "unknown" and "quote_year_unconfirmed" in (n.get("reason") or "")
    add("F4-noyear", "年份无法确认时保持待确认", "T-04=unknown、reason 含 quote_year_unconfirmed",
        f"official={n.get('official')}、reason={n.get('reason')}", "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-noyear/summary.json")

    rc, so, se, out = pipeline("F4-unread", HB / "计划表-T04-1800.xlsx", FIX / "manifest-unread.json")
    n = official(out) if rc == 0 else {}
    ok = rc == 0 and n.get("official") == "unknown" and "source_not_read" in (n.get("reason") or "")
    add("F4-unread", "原件未读取时保持待确认", "T-04=unknown、reason 含 source_not_read",
        f"official={n.get('official')}、reason={n.get('reason')}", "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-unread/summary.json")

    # 同一天的“校内宣讲举行”不是报名截止证据（语义 + 主题双重判断）
    rc, so, se, out = pipeline("F4-event", HB / "计划表-T04-1800.xlsx", FIX / "manifest-event.json")
    n = official(out) if rc == 0 else {}
    rsn = n.get("reason") or ""
    ok = (rc == 0 and n.get("official") == "unknown"
          and ("quote_not_deadline" in rsn or "quote_topic_mismatch" in rsn))
    add("F4-event", "同一天的“校内宣讲举行”不得作为报名截止证据", 
        "T-04=unknown、reason 含 quote_not_deadline 或 quote_topic_mismatch",
        f"official={n.get('official')}、reason={rsn}", "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-event/summary.json")

    # “18 点半截止” → 18:30 通过；任务填 18:00 保持待确认
    rc, so, se, out = pipeline("F4-half-1830", HB / "计划表-T04-1830.xlsx", FIX / "manifest-half.json")
    n = official(out) if rc == 0 else {}
    ok = rc == 0 and n.get("official") == "confirmed" and n.get("precision") == "minute"
    add("F4-half-1830", "“18 点半截止”匹配 18:30", "T-04=confirmed/minute",
        f"official={n.get('official')}、precision={n.get('precision')}、reason={n.get('reason')}",
        "PASS" if ok else "FAIL", "runs/fix-cases/F4-half-1830/summary.json")

    rc, so, se, out = pipeline("F4-half-1800", HB / "计划表-T04-1800.xlsx", FIX / "manifest-half.json")
    n = official(out) if rc == 0 else {}
    rsn = n.get("reason") or ""
    ok = (rc == 0 and n.get("official") == "unknown" and "due_time_mismatch" in rsn
          and "(18, 30)" in rsn and "(18, 0)" in rsn)
    add("F4-half-1800", "“18 点半截止”不得确认 18:00", 
        "T-04=unknown、reason 含 due_time_mismatch(notice=(18, 30),task=(18, 0))",
        f"official={n.get('official')}、reason={rsn}", "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-half-1800/summary.json")

    # 来源没有读取记录（字段缺失）→ 保持待确认
    rc, so, se, out = pipeline("F4-read-none", HB / "计划表-T04-1800.xlsx", FIX / "manifest-read-none.json")
    n = official(out) if rc == 0 else {}
    ok = rc == 0 and n.get("official") == "unknown" and "source_not_read" in (n.get("reason") or "")
    add("F4-read-none", "来源没有读取记录时保持待确认", "T-04=unknown、reason 含 source_not_read",
        f"official={n.get('official')}、reason={n.get('reason')}", "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-read-none/summary.json")

    # simulation 登记表省略 --isolation：不得产出 formal / simulated=false
    # 事项不同但日期相同：作品材料提交证据误挂到报名任务 → 报名截止待确认
    rc, so, se, out = pipeline("F4-topic", HB / "计划表-T04-1800.xlsx", FIX / "manifest-topic.json")
    ok = False
    detail = f"exit={rc}"
    if rc == 0:
        s = load(out / "summary.json")
        n = node(s.get("official_nodes", []), "T-04")
        imp = task(load(out / "imported.json"), "T-04")
        envn = node(load(out / "env.full.json").get("official_nodes", []), "T-04")
        md = (out / "pipeline-output.md").read_text(encoding="utf-8")
        ok = (n.get("official") == "unknown" and "quote_topic_mismatch" in (n.get("reason") or "")
              and imp.get("due_is_official") is None and envn.get("official") == "unknown"
              and "未知（保护）" in md and "已确证(confirmed)" not in md)
        detail = (f"summary={n.get('official')}({n.get('reason')})、imported={imp.get('due_is_official')}、"
                  f"env={envn.get('official')}、§9保护={'未知（保护）' in md}")
    add("F4-topic", "作品材料提交证据误挂报名任务（日期相同）：按事项拒绝",
        "T-04=unknown、reason 含 quote_topic_mismatch、imported=None、env=unknown、§9=未知（保护）",
        detail, "PASS" if ok else "FAIL", "runs/fix-cases/F4-topic/summary.json、imported.json、pipeline-output.md")

    # 同一报名任务两条并列证据 11/29 与 11/30：无论 Excel 填哪天都待确认
    for cid, wb in [("F4-conflict-1129", HB / "计划表-T04-1800.xlsx"),
                    ("F4-conflict-1130", FIX / "T04-1130.xlsx")]:
        rc, so, se, out = pipeline(cid, wb, FIX / "manifest-conflict.json")
        ok = False
        detail = f"exit={rc}"
        if rc == 0:
            s = load(out / "summary.json")
            n = node(s.get("official_nodes", []), "T-04")
            imp = task(load(out / "imported.json"), "T-04")
            envn = node(load(out / "env.full.json").get("official_nodes", []), "T-04")
            md = (out / "pipeline-output.md").read_text(encoding="utf-8")
            cands = n.get("candidates") or []
            dates = {tuple(c.get("date") or []) for c in cands}
            ok = (n.get("official") == "unknown" and "official_evidence_conflict" in (n.get("reason") or "")
                  and len(cands) == 2 and dates == {(2026, 11, 29), (2026, 11, 30)}
                  and all(c.get("source_ref") and c.get("locator") and c.get("quote") for c in cands)
                  and imp.get("due_is_official") is None and envn.get("official") == "unknown"
                  and "2026-11-29" in md and "2026-11-30" in md
                  and "EV-18" in md and "EV-40" in md and "六、（一）" in md
                  and "未知（保护）" in md)
            detail = (f"summary={n.get('official')}、candidates={len(cands)}、dates={sorted(dates)}、"
                      f"imported={imp.get('due_is_official')}、env={envn.get('official')}、"
                      f"report_dates={'2026-11-29' in md and '2026-11-30' in md}")
        add(cid, "同一报名任务两条并列证据日期冲突：不按 Excel 取其一",
            "T-04=unknown、reason 含 official_evidence_conflict、候选 2 条(11/29,11/30) 含来源/定位/引文、"
            "imported=None、env=unknown、§9=未知（保护）",
            detail, "PASS" if ok else "FAIL",
            f"runs/fix-cases/{cid}/summary.json、imported.json、pipeline-output.md")

    # 同一事项日期一致（一条只写日期）→ 可确认，全链一致
    rc, so, se, out = pipeline("F4-consistent", HB / "计划表-T04-1800.xlsx", FIX / "manifest-consistent.json")
    ok = False
    detail = f"exit={rc}"
    if rc == 0:
        s = load(out / "summary.json")
        n = node(s.get("official_nodes", []), "T-04")
        imp = task(load(out / "imported.json"), "T-04")
        envn = node(load(out / "env.full.json").get("official_nodes", []), "T-04")
        md = (out / "pipeline-output.md").read_text(encoding="utf-8")
        cands = n.get("candidates") or []
        dates = {tuple(c.get("date") or []) for c in cands}
        ok = (n.get("official") == "confirmed" and len(cands) == 2
              and dates == {(2026, 11, 29)}
              and imp.get("due_is_official") is True and envn.get("official") == "confirmed"
              and "已确证(confirmed)" in md)
        detail = (f"summary={n.get('official')}、candidates={len(cands)}、dates={sorted(dates)}、"
                  f"imported={imp.get('due_is_official')}、env={envn.get('official')}、"
                  f"§9已确证={'已确证(confirmed)' in md}")
    add("F4-consistent", "同一报名任务两条证据日期一致：可确认且全链一致",
        "T-04=confirmed、候选 2 条同为 11/29、imported=True、env=confirmed、§9=已确证(confirmed)",
        detail, "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-consistent/summary.json、imported.json、pipeline-output.md")

    rc, so, se, out = pipeline("F4-sim-omitted", BASE_WB, FIX / "manifest-sim.json", isolation=None)
    ok = False
    detail = f"exit={rc}"
    if rc == 0:
        s = load(out / "summary.json")
        envf = load(out / "env.full.json")
        mcr = load(out / "mc-result.json")
        mfm = load(out / "materials-manifest.json")
        imp = load(out / "imported.json")
        io = load(out / "interop1.json")
        tm = load(out / "tm.json")
        md = (out / "pipeline-output.md").read_text(encoding="utf-8")
        mcmd = (out / "mc-report.md").read_text(encoding="utf-8")
        n = official(out)
        marks = {
            "summary": s.get("simulated") is True and s.get("mode") == "simulation",
            "env.full": envf.get("simulated") is True and envf.get("mode") == "simulation",
            "mc-result": mcr.get("simulated") is True and mcr.get("mode") == "simulation",
            "materials-manifest": mfm.get("simulated") is True,
            "imported": imp.get("simulated") is True,
            "interop1": io.get("simulated") is True,
            "tm": tm.get("simulated") is True,
        }
        ok = (all(marks.values())
              and s.get("mode") != "formal" and s.get("simulated") is not False
              and n.get("official") == "unknown"
              and "模拟" in md and "禁止作为正式结论" in md
              and "模拟" in mcmd)
        detail = ("marks=" + ",".join(k for k, v in marks.items() if v)
                  + "；missing=" + ",".join(k for k, v in marks.items() if not v)
                  + f"；mode={s.get('mode')}；simulated={s.get('simulated')}"
                  + f"；T04={n.get('official')}({n.get('reason')})"
                  + f"；report_mock={'模拟' in md}")
    add("F4-sim-omitted", "simulation 登记表省略 --isolation：全链标记模拟且不产出正式截止结论",
        "exit=0、mode=simulation、simulated=true（summary/env/tm/interop/imported/mc/manifest）、"
        "T-04=unknown、报告含模拟/禁止作为正式结论",
        detail, "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-sim-omitted/{summary,env.full,mc-result,materials-manifest,tm,interop1,imported}.json")

    rc, so, se, out = pipeline("F4-sim-real", BASE_WB, FIX / "manifest-sim.json", isolation="real")
    j = parse_last_json(so)
    ok = rc == 7 and j.get("fatal") == "ISOLATION_MISMATCH" and not out.exists()
    add("F4-sim-real", "simulation 登记表不得以 --isolation real 进入正式结果",
        "exit=7、fatal=ISOLATION_MISMATCH、out 不存在",
        f"exit={rc}、fatal={j.get('fatal')}、out_exists={out.exists()}", "PASS" if ok else "FAIL",
        "runs/fix-cases/F4-sim-real（应不存在）")

    # isolation 空白/大小写：统一口径传播
    for cid, man, iso in [
        ("F4-iso-space", FIX / "manifest-sim-space.json", None),
        ("F4-iso-case", FIX / "manifest-sim-case.json", None),
        ("F4-iso-cli-space", BASE_MAN, " Simulation "),
    ]:
        rc, so, se, out = pipeline(cid, BASE_WB, man, isolation=iso)
        ok = False
        detail = f"exit={rc}"
        if rc == 0:
            s = load(out / "summary.json")
            marks = sim_marks(out)
            n = node(s.get("official_nodes", []), "T-04")
            md = (out / "pipeline-output.md").read_text(encoding="utf-8")
            mcmd = (out / "mc-report.md").read_text(encoding="utf-8")
            ok = (s.get("mode") == "simulation" and s.get("simulated") is True
                  and all(marks.values()) and n.get("official") == "unknown"
                  and "模拟" in md and "禁止作为正式结论" in md and "模拟" in mcmd)
            detail = (f"mode={s.get('mode')}、simulated={s.get('simulated')}、"
                      f"marks_ok={sum(marks.values())}/{len(marks)}、missing={[k for k,v in marks.items() if not v]}、"
                      f"T04={n.get('official')}、report_mock={'模拟' in md}")
        add(cid, f"isolation 归一化（{iso if iso is not None else '登记表'}）→ 全链模拟",
            "exit=0、mode=simulation、simulated=true（summary/tm/interop1/imported/env*/mc/manifest）、"
            "T-04=unknown、报告含模拟/禁止作为正式结论",
            detail, "PASS" if ok else "FAIL",
            f"runs/fix-cases/{cid}/{{summary,tm,interop1,imported,env.full,mc-result,materials-manifest}}.json")

    # 末尾空格的 simulation + 显式 real → 仍拒绝且不创建输出
    rc, so, se, out = pipeline("F4-iso-space-real", BASE_WB, FIX / "manifest-sim-space.json",
                               isolation="real")
    j = parse_last_json(so)
    ok = rc == 7 and j.get("fatal") == "ISOLATION_MISMATCH" and not out.exists()
    add("F4-iso-space-real", "末尾空格 simulation + 显式 --isolation real：仍拒绝",
        "exit=7、fatal=ISOLATION_MISMATCH、out 不存在",
        f"exit={rc}、fatal={j.get('fatal')}、out_exists={out.exists()}",
        "PASS" if ok else "FAIL", "runs/fix-cases/F4-iso-space-real（应不存在）")

    # 无法识别的非空 isolation → 输入错误，不创建输出目录
    for cid, man, iso, src in [
        ("F4-iso-invalid-manifest", FIX / "manifest-iso-invalid.json", None, "planner-manifest.isolation"),
        ("F4-iso-invalid-cli", BASE_MAN, "bogus", "--isolation"),
    ]:
        rc, so, se, out = pipeline(cid, BASE_WB, man, isolation=iso)
        j = parse_last_json(so)
        ok = (rc == 2 and j.get("fatal") == "ISOLATION_INVALID"
              and (j.get("detail") or {}).get("source") == src and not out.exists())
        add(cid, f"非法 isolation（{src}）→ 输入错误且不创建输出",
            "exit=2、fatal=ISOLATION_INVALID、source 正确、out 不存在",
            f"exit={rc}、fatal={j.get('fatal')}、source={(j.get('detail') or {}).get('source')}、"
            f"out_exists={out.exists()}", "PASS" if ok else "FAIL",
            f"runs/fix-cases/{cid}（应不存在）")

    # MC 直接入口同样归一化/拒绝
    mc_dir = fresh(RUNS / "F4-iso-mc")
    rc, so, se = run([PKG / "skills-snapshot/material_checker.py", "manifest",
                      "--xlsx", rel(BASE_WB), "--out", rel(mc_dir / "materials-manifest.json"),
                      "--project-id", "fix-F4-iso-mc", "--isolation", " Simulation "])
    ok = False
    detail = f"exit={rc}"
    if rc == 0:
        d = load(mc_dir / "materials-manifest.json")
        ok = d.get("isolation") == "simulation" and d.get("simulated") is True and d.get("mode") == "simulation"
        detail = f"isolation={d.get('isolation')}、simulated={d.get('simulated')}、mode={d.get('mode')}"
    add("F4-iso-mc", "MC 直接入口：isolation 空白/大小写归一化", 
        "exit=0、materials-manifest.isolation=simulation、simulated=true、mode=simulation",
        detail, "PASS" if ok else "FAIL", "runs/fix-cases/F4-iso-mc/materials-manifest.json")

    # ---------- F5 排期/材料 ----------
    rc, so, se, out = pipeline("F5-remaining", FIX / "plan-remaining.xlsx", BASE_MAN)
    ok = False
    detail = f"exit={rc}"
    if rc == 0:
        tm = load(out / "tm.json"); io = load(out / "interop1.json")
        imp = load(out / "imported.json"); env = load(out / "env.full.json")
        t_tm, t_io, t_imp = task(tm, "T-04"), task(io, "T-04"), task(imp, "T-04")
        t_env = task(env, "T-04")
        t5_imp = task(imp, "T-05")
        rcc, soc, sec = run([ENGINE, "check", "--json", str(out / "imported.json"), "--today", TODAY])
        chk = parse_last_json(soc) if rcc == 0 else {}
        pt = ((chk.get("summary") or {}).get("per_task") or {}).get("T-04", {})
        ok = (t_tm.get("remaining_days_user") == 31 and t_io.get("remaining_days_user") == 31
              and t_imp.get("remaining_days_user") == 31
              and (t_env.get("user") or {}).get("remaining_days_user") == 31
              and (t_env.get("user") or {}).get("actual_start") == "2026-11-23 09:00:00"
              and t5_imp.get("actual_finish") == "2026-12-05 18:00:00"
              and str(pt.get("projected_finish", "")).startswith("2027-01-10")
              and "user_remaining" in (pt.get("projection_source") or ""))
        detail = (f"tm={t_tm.get('remaining_days_user')}、io={t_io.get('remaining_days_user')}、"
                  f"imp={t_imp.get('remaining_days_user')}、env_user={ (t_env.get('user') or {}).get('remaining_days_user') }、"
                  f"T05_af={t5_imp.get('actual_finish')}、projected={pt.get('projected_finish')}、"
                  f"source={pt.get('projection_source')}")
    add("F5-remaining", "剩余工期 31 天经二次导入仍用于动态排期；实际开始/完成保留",
        "tm/interop1/imported/env 均保留 31；T-05 实际完成保留；projected_finish=2027-01-10 且 source 含 user_remaining",
        detail, "PASS" if ok else "FAIL", "runs/fix-cases/F5-remaining/*.json")

    rc, so, se, out = pipeline("F5-duplicate", FIX / "plan-duplicate.xlsx", BASE_MAN)
    ok = False; detail = f"exit={rc}"
    if rc == 0:
        env = load(out / "env.full.json"); io = load(out / "interop1.json"); imp = load(out / "imported.json")
        n04, n12 = node(env.get("official_nodes", []), "T-04"), node(env.get("official_nodes", []), "T-12")
        i04 = next((n for n in io.get("official_nodes", []) if n.get("node_id") == "N04"), {})
        i12 = next((n for n in io.get("official_nodes", []) if n.get("node_id") == "N12"), {})
        t04, t12 = task(imp, "T-04"), task(imp, "T-12")
        ok = (n04.get("official") == "confirmed" and n12.get("official") == "unknown"
              and i04.get("official") == "confirmed" and i12.get("official") == "unknown"
              and t04.get("due_is_official") is True and t12.get("due_is_official") is None)
        detail = (f"env T04={n04.get('official')}/T12={n12.get('official')}、"
                  f"io N04={i04.get('official')}/N12={i12.get('official')}、"
                  f"imp T04={t04.get('due_is_official')}/T12={t12.get('due_is_official')}")
    add("F5-duplicate", "两项任务同名时按任务 ID 关联官方节点，各级状态一致",
        "env T04=confirmed/T12=unknown、interop N04=confirmed/N12=unknown、imported T04=True/T12=None",
        detail, "PASS" if ok else "FAIL", "runs/fix-cases/F5-duplicate/{env.full,interop1,imported}.json")

    rc, so, se, out = pipeline("F5-materials", FIX / "plan-material-mismatch.xlsx", BASE_MAN,
                               MAT / "materials-ambiguous")
    ok = False; detail = f"exit={rc}"
    if rc == 0:
        mc = load(out / "mc-result.json"); m1, m7 = mat(mc, "M-01"), mat(mc, "M-07")
        md = (out / "pipeline-output.md").read_text(encoding="utf-8")
        ok = (m1.get("status") == "generic_match_pending" and m7.get("status") == "generic_match_pending"
              and "M-01" not in mc["summary"]["submitted"] and "M-07" not in mc["summary"]["submitted"]
              and "待人工确认" in md)
        detail = f"M-01={m1.get('status')}、M-07={m7.get('status')}、submitted={mc['summary']['submitted']}"
    add("F5-materials", "0 字节“作品报名说明.pdf”不得同时判作品说明书/报名表已提交",
        "M-01/M-07=generic_match_pending、均不在 submitted、报告含待人工确认",
        detail, "PASS" if ok else "FAIL", "runs/fix-cases/F5-materials/mc-result.json")

    rc, so, se, out = pipeline("F5-multi-claim", FIX / "plan-material-mismatch.xlsx", BASE_MAN,
                               MAT / "materials-multi-claim")
    ok = False; detail = f"exit={rc}"
    if rc == 0:
        mc = load(out / "mc-result.json"); m1, m7 = mat(mc, "M-01"), mat(mc, "M-07")
        ok = ("作品说明书报名表.pdf" in mc["summary"].get("ambiguous_files", [])
              and m1.get("status") == "generic_match_pending" and m7.get("status") == "generic_match_pending"
              and "M-01" not in mc["summary"]["submitted"] and "M-07" not in mc["summary"]["submitted"])
        detail = (f"ambiguous={mc['summary'].get('ambiguous_files')}、M-01={m1.get('status')}、"
                  f"M-07={m7.get('status')}、submitted={mc['summary']['submitted']}")
    add("F5-multi-claim", "同一文件命中多项材料时全部转人工确认",
        "ambiguous_files 含 作品说明书报名表.pdf、M-01/M-07=generic_match_pending、不在 submitted",
        detail, "PASS" if ok else "FAIL", "runs/fix-cases/F5-multi-claim/mc-result.json")

    # ---------- 汇总 ----------
    ok_all = all(x["status"] == "PASS" for x in STEPS)
    fp_ver = ""
    try:
        fp_ver = subprocess.run([FFPROBE, "-version"], capture_output=True, text=True,
                                timeout=15).stdout.splitlines()[0]
    except Exception:
        fp_ver = FFPROBE
    lines = [f"# v1.1.3 修复复跑（{TODAY}）  总判定: {'PASS' if ok_all else 'FAIL'}", "",
             f"- Python: {sys.version.split()[0]}",
             f"- ffprobe: {fp_ver}",
             f"- ZIP: {Path(a.zip).name if a.zip else '未提供'}", "",
             "| # | 用例 | 预期 | 实际 | 判定 | 证据 |", "|---|---|---|---|---|---|"]
    for x in STEPS:
        lines.append(f"| {x['id']} | {x['item']} | {x['expected']} | {x['actual']} | **{x['status']}** | {x['evidence']} |")
    lines += ["", "## 实跑命令与退出码", "", "```text"]
    for x in LOG:
        lines += [f"$ {x['cmd']}", f"[exit {x['rc']}]", x["stdout"][:800]]
        if x["stderr"]:
            lines += [f"[stderr] {x['stderr'][:400]}"]
        lines.append("")
    lines += ["```", "", "## 说明", "",
              "- F1 的 ZIP 用例需在最终打包后用 `--zip` 指定；解压后两套验收脚本均从解压目录执行。",
              "- F2 前三种入口均实际读取 720P 样例并通过；F2-none 使用临时空目录作为子进程 PATH 并清除 ZST_FFPROBE，"
              "不传 --ffprobe，避免系统 ffprobe 造成假阳性。",
              "- F3 视频不通过已进入 `missing_effective`/`action_required`，不再只凭 submitted 判断齐全。",
              "- 新增 F3-range-*：两种区间写法 × 2/300/480/481 秒，300–480 秒为通过区间，报告同时显示上下限。",
              "- 新增 F3-mixed-*：30 秒到 10 分钟=30–600、1 分钟到 90 秒=60–90，含边界/区间外与下限>上限待确认。",
              "- 新增 F4-topic/conflict/consistent：按事项判断、并列日期冲突不确认、日期一致可确认，汇总/导入/§9 一致。",
              "- 新增 F4-iso-*：isolation 去空白+大小写归一化；非法非空值 exit 2 且不创建输出。",
              "- F4 保留正式模式缺证据/无效 JSON/空证据失败行为（由原 6 项专项验收覆盖）；"
              "simulation 登记表省略 --isolation 时全链标记模拟且官方截止保持 unknown。",
              "- F5 冻结 task_scheduler 不导出用户列，管道在 interop 导出后与 imported 回写前补回。"]
    (RUNS / "command-log.json").write_text(json.dumps(LOG, ensure_ascii=False, indent=1), encoding="utf-8")
    (RUNS / "command-log.txt").write_text("\n\n".join(
        f"$ {x['cmd']}\n[exit {x['rc']}]\n{x['stdout']}" + (f"\n[stderr] {x['stderr']}" if x["stderr"] else "")
        for x in LOG), encoding="utf-8")
    (PKG / "RESULTS-fix-cases.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    vp = PKG / "verification.json"
    ver = load(vp) if vp.exists() else {}
    ver["fix_cases"] = {"date": TODAY, "overall": "PASS" if ok_all else "FAIL",
                        "zip": str(a.zip) if a.zip else None, "ffprobe": fp_ver, "steps": STEPS}
    vp.write_text(json.dumps(ver, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(lines))
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
