#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智赛通三技能联调入口（v1.1.0）。
用法:
  python3 run_pipeline.py --workbook <任务管理.xlsx> --project-id <id>
      --planner-manifest <planner-manifest.json>
      [--materials-dir <目录>] [--isolation simulation|real|unknown]
      [--out <输出目录>] [--today YYYY-MM-DD] [--task-refs refs.json]
      [--ffprobe <路径>] [--rehearsal]
链路: TM analyze/check → JS 信封(适配 v101) → interop1 导入 → 调度回写(rev+1)
      → MC manifest/check/link(materials 写回) → pipeline-output.md + summary.json
正式模式必须提供 --planner-manifest；内置演示模板仅在 --rehearsal 显式启用时使用。
F-1：planner-manifest 的显式 is_file_material / allowed_formats 透传给 MC manifest；
     也可用 --material-types 指定独立显式类型文件（优先级更高）。
F-5：官方节点按 Task Manager 的 due_is_official / official_evidence 映射 confirmed/unknown；
     §9 风险表使用同一 official_label 并传入 tm_risks。
v1.1.0：正式模式强制校验 planner-manifest 证据清单（缺失/JSON 无效/关键证据为空 → exit 6）；
     内置演示模板仅在 --rehearsal 显式启用时使用，输出标记模拟状态；视频参数由 ffprobe 实测。
冻结技能只读；--out 已存在时 exit 4 拒绝写入（历史保护）。"""
import argparse, copy, json, os, shutil, subprocess, sys
from datetime import date, datetime
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent        # 验收包根
sys.path.insert(0, str(PKG / "adapters"))
import zst_adapter_v101 as A
# 冻结件复用：默认包内只读副本（与已安装版本 sha256 一致，见 MANIFEST）；
# 接工作空间原件用 --engine ../../campus-task-manager/scripts/task_scheduler.py
ENGINE = Path(os.environ.get("ZST_ENGINE", str(PKG / "reference-copies" / "task_scheduler.py")))
MC = Path(os.environ.get("ZST_MC", str(PKG / "skills-snapshot" / "material_checker.py")))
DEFAULT_MANIFEST = {
    "competition": {"name": "（请替换为 planner 报告标题）", "edition_conflicts": []},
    "sources": [{"source_id": "SRC-01", "kind": "user_file", "ref": "(planner 登记)",
                 "content_sha256": "", "self_declared_official": None,
                 "read_status": "not_read", "read_by": "campus-competition-planner@0.3.1",
                 "read_at": None}],
    "evidence": [], "node_annotations": {}}


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if "Traceback" in p.stdout + p.stderr:
        raise RuntimeError(p.stderr[:400])
    try:
        return p.returncode, json.loads(p.stdout)
    except Exception:
        return p.returncode, {"raw": (p.stdout or p.stderr)[:300]}


def fatal(code, detail, hint, exit_code=6):
    """统一失败出口：不创建输出目录、不生成成功报告。"""
    print(json.dumps({"ok": False, "fatal": code, "detail": detail, "hint": hint},
                     ensure_ascii=False))
    sys.exit(exit_code)


VALID_ISOLATION = ("real", "simulation", "unknown")


def normalize_isolation(value, source="--isolation"):
    """统一隔离口径：去首尾空白 + 小写；空值视为 unknown，非空未知值直接输入错误。"""
    if value is None:
        return "unknown"
    s = str(value).strip().lower()
    if not s:
        return "unknown"
    if s not in VALID_ISOLATION:
        fatal("ISOLATION_INVALID",
              {"source": source, "value": value, "allowed": list(VALID_ISOLATION)},
              "isolation 只能是 real / simulation / unknown（忽略首尾空白与大小写）；"
              "无法识别的值不会静默进入 formal",
              exit_code=2)
    return s


USER_FIELDS = ("remaining_days_user", "actual_start", "actual_finish",
               "progress_user", "progress_planned", "status_user")


def carry_user_fields(dst_tasks, src_tasks):
    """把 TM 读到的用户字段补回 interop/imported（冻结 task_scheduler 不导出这些列）。"""
    by_id = {A.normalize_task_id(t.get("id", ""))[0]: t for t in src_tasks}
    for t in dst_tasks:
        src = by_id.get(A.normalize_task_id(t.get("id", ""))[0])
        if not src:
            continue
        for f in USER_FIELDS:
            if src.get(f) is not None:
                t[f] = src[f]
    return dst_tasks


def _cand_label(c):
    d = c.get("date") or []
    try:
        out = f"{int(d[0]):04d}-{int(d[1]):02d}-{int(d[2]):02d}"
    except Exception:
        out = str(d)
    t = c.get("time")
    if t:
        out += f" {int(t[0]):02d}:{int(t[1]):02d}"
    return out


def official_candidates_md(env):
    """官方截止证据冲突时，列出每个候选日期及其来源/定位/引文。"""
    rows = []
    for n in env.get("official_nodes", []):
        cands = n.get("official_candidates") or []
        if n.get("official") != "unknown" or len(cands) < 2:
            continue
        dates = {tuple(c.get("date") or []) for c in cands}
        times = {tuple(c.get("time")) for c in cands if c.get("time")}
        if len(dates) <= 1 and len(times) <= 1:
            continue
        for c in cands:
            rows.append((n["label"], _cand_label(c), c.get("evidence_id") or "",
                         c.get("source_ref") or c.get("source_id") or "",
                         c.get("locator") or "",
                         (c.get("quote") or "").replace("|", "\\|")))
    if not rows:
        return ""
    lines = ["## 官方截止证据候选（存在冲突，均未确认）", "",
             "| 任务 | 候选日期 | 证据 | 来源 | 定位 | 引文 |",
             "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| " + " | ".join(str(x) for x in r) + " |")
    lines.append("")
    lines.append("> 同一任务存在多个并列候选且无明确更正/作废说明时，官方截止保持「待确认」，不按 Excel 日期取其一。")
    return "\n".join(lines)


def load_manifest_for_run(path, rehearsal):
    """正式模式必须提供有效证据清单；演练模式才允许落到内置模板。"""
    if not path:
        if not rehearsal:
            fatal("PLANNER_MANIFEST_REQUIRED", {"argument": "--planner-manifest"},
                  "正式运行必须提供有效的 planner-manifest.json；仅演示请显式加 --rehearsal")
        return copy.deepcopy(DEFAULT_MANIFEST), "builtin-demo"
    p = Path(path)
    if not p.is_file():
        fatal("PLANNER_MANIFEST_NOT_FOUND", {"path": str(p)},
              "证据清单文件不存在；请检查 --planner-manifest 路径")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        fatal("PLANNER_MANIFEST_INVALID_JSON", {"path": str(p), "error": str(e)[:300]},
              "planner-manifest.json 不是有效 JSON；请修复后重跑")
    if not isinstance(data, dict):
        fatal("PLANNER_MANIFEST_INVALID_SCHEMA", {"path": str(p), "type": type(data).__name__},
              "planner-manifest.json 顶层必须是对象")
    comp = data.get("competition")
    if not isinstance(comp, dict) or not str(comp.get("name") or "").strip():
        fatal("PLANNER_MANIFEST_INVALID_SCHEMA", {"path": str(p), "missing": "competition.name"},
              "证据清单缺少 competition.name")
    if not rehearsal and "请替换" in str(comp.get("name")):
        fatal("PLANNER_MANIFEST_PLACEHOLDER", {"path": str(p), "competition": comp.get("name")},
              "检测到内置演示占位标题；正式运行请提供真实 planner-manifest，演示请加 --rehearsal")
    if not rehearsal:
        sources = data.get("sources") or []
        evidence = data.get("evidence") or []
        sids = {s.get("source_id") for s in sources if isinstance(s, dict) and s.get("source_id")}
        valid_ev = [e for e in evidence if isinstance(e, dict) and e.get("evidence_id")
                    and e.get("source_id") in sids and (e.get("locator") or "").strip()
                    and (e.get("quote") or "").strip()]
        if not sources or not valid_ev:
            fatal("PLANNER_MANIFEST_EVIDENCE_EMPTY",
                  {"path": str(p), "sources": len(sources), "evidence": len(evidence),
                   "valid_evidence": len(valid_ev)},
                  "关键证据为空：sources/evidence 至少各一条且证据需含 source_id/locator/quote")
    return data, str(p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workbook", required=True)
    ap.add_argument("--project-id", required=True)
    ap.add_argument("--materials-dir")
    ap.add_argument("--isolation", default=None,
                    help="real|simulation|unknown；首尾空白忽略、大小写不敏感；省略则按登记表推断")
    ap.add_argument("--out", default=str(PKG / "run-output"))
    ap.add_argument("--today", default=date.today().isoformat())
    ap.add_argument("--planner-manifest")
    ap.add_argument("--task-refs")
    ap.add_argument("--material-types")   # F-1 独立显式材料类型文件
    ap.add_argument("--rehearsal", action="store_true",
                    help="显式启用演练模式：允许使用内置演示模板，输出标记为模拟数据")
    ap.add_argument("--ffprobe", help="ffprobe 可执行文件路径；缺省读 ZST_FFPROBE 或 PATH")
    a = ap.parse_args()
    out = Path(a.out)
    if out.exists():
        # 收尾修订：已存在的输出目录一律保护——报错退出，不删除、不覆盖、不清理
        print(json.dumps({"fatal": "OUT_EXISTS", "path": str(out),
                          "hint": "输出目录已存在，为避免污染历史结果已拒绝运行；请换 --out 目录"}, ensure_ascii=False))
        sys.exit(4)
    # v1.1.0：先校验证据清单，再检查材料目录/创建输出；失败时不会留下“成功报告”
    manifest, manifest_ref = load_manifest_for_run(a.planner_manifest, a.rehearsal)
    requested_iso = normalize_isolation(a.isolation, "--isolation")
    manifest_iso = normalize_isolation(manifest.get("isolation"), "planner-manifest.isolation")
    if a.rehearsal:
        mode, isolation = "rehearsal", "simulation"
    elif manifest_iso == "simulation":
        # 显式 real 一律拒绝；省略 --isolation 时沿用登记表的 simulation，不得产出 formal。
        if requested_iso == "real":
            fatal("ISOLATION_MISMATCH",
                  {"manifest_isolation": manifest_iso, "requested_isolation": requested_iso,
                   "manifest": manifest_ref},
                  "标为 simulation 的登记表不得以 --isolation real 进入正式结果；请改用 --isolation simulation 或更正登记表",
                  exit_code=7)
        mode, isolation = "simulation", "simulation"
    else:
        mode = "formal"
        isolation = (requested_iso if requested_iso != "unknown"
                     else (manifest_iso if manifest_iso in ("real", "simulation") else "unknown"))
    # 任何 isolation=simulation 的运行都按模拟处理，不能出现“simulation 隔离 + formal”组合。
    simulated = mode in ("rehearsal", "simulation") or isolation == "simulation"
    if simulated and mode == "formal":
        mode = "simulation"
    if a.materials_dir:
        mdir = Path(a.materials_dir)
        if not mdir.is_dir():
            # F-3：显式传入不存在的目录 → 明确报路径并非零退出，不静默按空目录处理
            print(json.dumps({"fatal": "MATERIALS_DIR_NOT_FOUND", "path": str(mdir),
                              "hint": "材料目录不存在；如需待提交清单请省略 --materials-dir"},
                             ensure_ascii=False))
            sys.exit(5)
    out.mkdir(parents=True)

    rc, ana = run([sys.executable, str(ENGINE), "analyze", "--xlsx", a.workbook,
                   "--out-json", str(out / "tm.json"), "--isolation", isolation, "--today", a.today])
    assert rc == 0, ana
    rc, chk = run([sys.executable, str(ENGINE), "check", "--json", str(out / "tm.json"), "--today", a.today])
    summary, tmproj = chk["summary"], json.loads((out / "tm.json").read_text(encoding="utf-8"))
    # 模拟标记写入 TM 项目文件（冻结脚本不感知该字段；interop 导出会忽略未知键）。
    tmproj["simulated"], tmproj["mode"] = simulated, mode
    tmproj.setdefault("meta", {})["simulated"] = simulated
    tmproj["meta"]["mode"] = mode
    if simulated:
        # 模拟运行不得在 TM 层保留“官方截止”结论；清空 due_is_official，后续 env/interop 全链 unknown。
        for t in tmproj.get("tasks", []):
            if t.get("due_is_official") is True:
                t["due_is_official"] = None
                t["official_simulation_downgraded"] = True
                t.setdefault("issues", []).append(
                    "simulation_no_formal_conclusion: due_is_official cleared")
    (out / "tm.json").write_text(json.dumps(tmproj, ensure_ascii=False, indent=1), encoding="utf-8")
    env = A.build_envelope(a.project_id, isolation, manifest, summary, tmproj["tasks"],
                           simulated=simulated)
    env["mode"] = mode
    env["rehearsal"] = bool(a.rehearsal)
    env["simulated"] = simulated
    env["isolation_requested"] = requested_iso
    env["evidence_manifest"] = {"path": manifest_ref,
                                "sources": len(manifest.get("sources") or []),
                                "evidence": len(manifest.get("evidence") or [])}
    lerr = A.lint(env)
    (out / "env.json").write_text(json.dumps(env, ensure_ascii=False, indent=1), encoding="utf-8")

    rc, _ = run([sys.executable, str(ENGINE), "interop", "--export", "--json", str(out / "tm.json"),
                 "--out", str(out / "interop1.json")])
    io1 = json.loads((out / "interop1.json").read_text(encoding="utf-8"))
    io1["project_id"], io1["isolation"] = a.project_id, isolation
    io1["simulated"], io1["mode"] = simulated, mode
    # 剩余工期/实际开始/实际完成等列不在冻结 interop 导出字段内，管道补回并保留到二次导入
    carry_user_fields(io1.get("tasks", []), tmproj["tasks"])
    # F-5：导入 Task Manager 前完成官方状态校验——以信封（严格追溯）为准，
    # interop 里任何未被信封确认的 confirmed 一律降为 unknown，再交给 TM 导入。
    # 按任务 ID（而非任务名）关联官方节点；同名任务不能互相覆盖。
    env_task_off = {}
    for t in env["tasks"]:
        off = "unknown"
        for n in env["official_nodes"]:
            if n["node_id"] in (t.get("official_node_ref") or []):
                off = n["official"]
        env_task_off[t["task_id"]] = off
    env_node_off = {n["node_id"]: n["official"] for n in env["official_nodes"]}
    io_nodes = {n["node_id"]: n for n in io1["official_nodes"]}

    def _apply_node(n, off):
        if off != "confirmed":
            n["official"] = "unknown"
            n["evidence_required"] = True
            n["official_validation"] = "downgraded_by_pre_import_validation"
        else:
            n["official_validation"] = "confirmed_by_pre_import_validation"
        if n.get("official") == "confirmed" and not n.get("evidence"):
            n["official"], n["evidence_required"] = "unknown", True
            n["official_validation"] = "downgraded_missing_evidence"

    linked = set()
    for t in io1.get("tasks", []):
        canon = A.normalize_task_id(t.get("id", ""))[0]
        off = env_task_off.get(canon)
        if off is None:
            continue
        for nid in (t.get("official_node_ref") or []):
            n = io_nodes.get(nid)
            if n is None:
                continue
            _apply_node(n, off)
            linked.add(nid)
    # 未挂到任务的节点：先按 node_id，再仅在标签唯一时按标签兜底
    for n in io1["official_nodes"]:
        if n["node_id"] in linked:
            continue
        off = env_node_off.get(n["node_id"])
        if off is None:
            same = [x for x in env["official_nodes"] if x.get("label") == n.get("label")]
            off = same[0]["official"] if len(same) == 1 else "unknown"
        _apply_node(n, off)
    (out / "interop1.json").write_text(json.dumps(io1, ensure_ascii=False), encoding="utf-8")
    rc, imp = run([sys.executable, str(ENGINE), "interop", "--import-file", str(out / "interop1.json"),
                   "--out-json", str(out / "imported.json"), "--today", a.today])
    imported = json.loads((out / "imported.json").read_text(encoding="utf-8"))
    carry_user_fields(imported.get("tasks", []), tmproj["tasks"])
    imported["simulated"], imported["mode"] = simulated, mode
    imported.setdefault("meta", {})["simulated"] = simulated
    imported["meta"]["mode"] = mode
    (out / "imported.json").write_text(json.dumps(imported, ensure_ascii=False, indent=1), encoding="utf-8")
    rc, c2 = run([sys.executable, str(ENGINE), "check", "--json", str(out / "imported.json"), "--today", a.today])
    s2 = c2["summary"]
    ov = s2["overall_projection"]
    sched = [{"task_id": t["task_id"], "schedule": s2["per_task"].get(t["task_id"], {})} for t in env["tasks"]]
    proj = {"level": ov["level"], "note": ov["note"], "base_finish": s2["project_finish"],
            "dynamic_finish": s2.get("project_finish_dynamic"),
            "unknown_tasks": [x["task"] if isinstance(x, dict) else x for x in ov.get("excluded", [])]}
    env, cf = A.merge_round(env, [("campus-task-manager", {
        "project_id": a.project_id, "revision": {"project_rev": env["revision"]["project_rev"]},
        "_changed_fields": ["tasks_schedule", "projections"],
        "_changes": {"tasks_schedule": sched, "projections": proj}})])

    mcmd = [sys.executable, str(MC), "manifest", "--xlsx", a.workbook,
            "--out", str(out / "materials-manifest.json"),
            "--project-id", a.project_id, "--isolation", isolation]
    if a.planner_manifest:
        mcmd += ["--planner-manifest", a.planner_manifest]
    if a.material_types:
        mcmd += ["--material-types", a.material_types]
    if a.rehearsal:
        mcmd += ["--rehearsal"]
    rc, mfm = run(mcmd)
    cmd = [sys.executable, str(MC), "check", "--manifest", str(out / "materials-manifest.json"),
           "--out-json", str(out / "mc-result.json"), "--out-md", str(out / "mc-report.md"), "--today", a.today]
    if a.materials_dir:
        cmd += ["--materials-dir", a.materials_dir]
    if a.task_refs:
        cmd += ["--task-refs", a.task_refs]
    if a.ffprobe:
        cmd += ["--ffprobe", a.ffprobe]
    if a.rehearsal:
        cmd += ["--rehearsal"]
    rc, mc = run(cmd)
    if rc != 0:
        raise RuntimeError(f"material_checker check rc={rc}: {mc}")
    (out / "env.head.json").write_text(json.dumps(env, ensure_ascii=False), encoding="utf-8")
    rc, lk = run([sys.executable, str(MC), "link", "--result", str(out / "mc-result.json"),
                  "--env", str(out / "env.head.json"), "--out", str(out / "env.full.json")])

    snap = A.planner_snippet(env, s2.get("risks"))
    cand_md = official_candidates_md(env)
    if mode == "rehearsal":
        banner = "> ⚠ 演练模式（模拟数据，禁止作为正式结论）：使用内置演示模板，官方日期缺乏证据时保持 unknown。\n"
    elif simulated:
        banner = ("> ⚠ 模拟模式（isolation=simulation，模拟数据，禁止作为正式结论）："
                  "登记表标记为 simulation，官方截止一律保持 unknown。\n")
    else:
        banner = "> 正式模式：planner-manifest 证据清单已通过校验。\n"
    md = (banner + f"# 三技能联调输出（run_pipeline @ {datetime.now().isoformat(timespec='seconds')}）\n"
          f"- mode: {mode} | simulated: {str(simulated).lower()} | isolation: {isolation} "
          f"(requested {requested_iso}) | as_of: {a.today}\n"
          f"- 证据清单: {manifest_ref} (sources={env['evidence_manifest']['sources']}, "
          f"evidence={env['evidence_manifest']['evidence']})\n"
          f"- lint(env@构建): {lerr or '无告警'} | 合并冲突: {[c.get('kind') for c in cf] or '无'} | env rev={env['revision']['project_rev']}\n"
          f"- TM: 任务{len(tmproj['tasks'])} 冲突{len(s2['conflicts'])} 风险{len(s2['risks'])} "
          f"整体预测{proj['level']} 基线完工{proj['base_finish']}\n"
          f"- MC: {json.dumps(mc.get('summary'), ensure_ascii=False)}\n\n{snap}\n\n"
          + (cand_md + "\n\n" if cand_md else "")
          + (out / "mc-report.md").read_text(encoding="utf-8"))
    (out / "pipeline-output.md").write_text(md, encoding="utf-8")
    (out / "summary.json").write_text(json.dumps({
        "project_id": a.project_id, "mode": mode, "rehearsal": bool(a.rehearsal),
        "simulated": simulated, "isolation": isolation, "isolation_requested": requested_iso,
        "evidence_manifest": env["evidence_manifest"],
        "rev": env["revision"]["project_rev"],
        "tm": {"tasks": len(tmproj["tasks"]), "risks": len(s2["risks"]), "conflicts": len(s2["conflicts"]),
                "overall": proj["level"]},
        "mc": mc.get("summary"), "lint_build": lerr, "merge_conflicts": [c.get("kind") for c in cf],
        "official_nodes": [{"node_id": n["node_id"], "label": n["label"], "official": n["official"],
                            "reason": n.get("official_reason"),
                            "precision": n.get("official_precision"),
                            "candidates": n.get("official_candidates") or []}
                           for n in env.get("official_nodes", [])]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": rc == 0, "out": str(out), "summary_file": str(out / "summary.json"),
                      "mode": mode, "simulated": simulated}, ensure_ascii=False))


if __name__ == "__main__":
    main()
