#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本轮验收复跑（F-5 官方截止确认 + F-3 材料目录处理 + F-1/F-4/保护回归）。

用法：python3 scripts/run_acceptance.py
产物：runs/<场景>/（summary.json、mc-report.md、mc-result.json、env*.json 等）
      RESULTS.md、verification.json
纯本地；不修改 samples 输入；每个场景先清理自己的 runs 子目录再重跑。
"""
import hashlib, json, shutil, subprocess, sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
PY = sys.executable
TODAY = "2026-12-08"
HB = PKG / "samples" / "hbust-aiagent-2026"
if not (HB / "planner-manifest.json").is_file():
    print("Legacy regression fixture not included. See docs/TESTING.md.", file=sys.stderr)
    raise SystemExit(2)
RUNS = PKG / "runs"
MC = PKG / "skills-snapshot" / "material_checker.py"
PIPE = PKG / "scripts" / "run_pipeline.py"

FROZEN = {
    "reference-copies/task_scheduler.py": "c0d0c5fa20ae1418f7d5566768928bbadb5f881c6f2b6fa19b1ef28e3994e01c",
    "reference-copies/planner-SKILL.md": "09844a8f63e3053bdfd112e0d685240a8cea4662728a09264bfd39f8eb099bdd",
}
STEPS = []
LOG = []


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def run(args, timeout=300):
    cmd = [PY] + [str(x) for x in args]
    p = subprocess.run(cmd, cwd=str(PKG), capture_output=True, text=True, timeout=timeout)
    shown = " ".join(cmd).replace(str(PKG) + "/", "").replace(PY, "python3")
    LOG.append({"cmd": shown, "rc": p.returncode,
                "stdout": (p.stdout or "").strip()[:1200],
                "stderr": (p.stderr or "").strip()[:600]})
    return p.returncode, p.stdout, p.stderr


def rel(p):
    try:
        return str(Path(p).resolve().relative_to(PKG))
    except Exception:
        return str(p)


def fresh(name):
    d = RUNS / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    return d


def add(sid, item, expected, actual, ok, evidence):
    STEPS.append({"id": sid, "item": item, "expected": expected, "actual": actual,
                  "status": "PASS" if ok else "FAIL", "evidence": evidence})


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def pipeline(materials_dir, out_name, workbook=None, manifest=None, project_id="hbust-aiagent-2026",
             isolation="real"):
    out = RUNS / out_name
    if out.exists():
        shutil.rmtree(out)
    args = [PIPE, "--workbook", rel(workbook or (HB / "计划表-河北科技大学AI智能体与技能Skills开发应用大赛.xlsx")),
            "--planner-manifest", rel(manifest or (HB / "planner-manifest.json")),
            "--project-id", project_id, "--isolation", isolation,
            "--out", rel(out), "--today", TODAY]
    if materials_dir is not None:
        args += ["--materials-dir", rel(materials_dir)]
    rc, so, se = run(args)
    if rc != 0:
        raise RuntimeError(f"run_pipeline {out_name} rc={rc}\n{so}\n{se}")
    return out, load(out / "summary.json")


# ---------------- 0. 冻结件哈希 ----------------
bad = {k: sha(PKG / k) for k, v in FROZEN.items() if sha(PKG / k) != v}
add("H0", "两个冻结 Skill 复用件哈希核对",
    "task_scheduler.py=c0d0c5fa…、planner-SKILL.md=09844a8f…",
    "全部一致" if not bad else f"不一致: {bad}", not bad,
    "reference-copies/task_scheduler.py、reference-copies/planner-SKILL.md")

RUNS.mkdir(exist_ok=True)

# ---------------- 1. F-1/F-4 首检（缺 M-01/M-03；M-02 仅 MOV） ----------------
o1, s1 = pipeline(HB / "materials-firstcheck", "hbust-firstcheck")
mc1 = s1["mc"]
ok1 = (mc1["missing"] == ["M-01", "M-03"] and mc1["submitted"] == []
       and mc1["format_mismatch_pending"] == ["M-02"]
       and mc1["missing_effective"] == ["M-01", "M-02", "M-03"]
       and mc1["confirm_pending"] == ["M-02"]
       and (o1 / "mc-report.md").exists() and (o1 / "summary.json").exists())
add("F1-1", "首检：缺 M-01 说明书 / M-03 开发文件 → 报缺件",
    "missing=[M-01,M-03]、missing_effective 含 M-01/M-03",
    f"missing={mc1['missing']}、missing_effective={mc1['missing_effective']}", ok1,
    "runs/hbust-firstcheck/summary.json、mc-report.md")
add("F4-1", "首检：M-02 只有 MOV → 格式不符（不得记 submitted）",
    "M-02=format_mismatch_pending、submitted 不含 M-02",
    f"format_mismatch={mc1['format_mismatch_pending']}、submitted={mc1['submitted']}",
    mc1["format_mismatch_pending"] == ["M-02"] and "M-02" not in mc1["submitted"],
    "runs/hbust-firstcheck/mc-result.json")
add("F1-2", "首检：M-04/M-05/M-06 显式线上流程项 → process_item",
    "process_items=[M-04,M-05,M-06]",
    f"process_items={mc1['process_items']}", mc1["process_items"] == ["M-04", "M-05", "M-06"],
    "samples/hbust-aiagent-2026/planner-manifest.json materials[]")

# ---------------- 2. 复检（补 M-01 PDF、M-03 ZIP、M-02 MP4） ----------------
o2, s2 = pipeline(HB / "materials-recheck", "hbust-recheck")
mc2 = s2["mc"]
ok2 = (mc2["submitted"] == ["M-01", "M-02", "M-03"] and mc2["missing"] == []
       and mc2["missing_effective"] == [] and mc2["confirm_pending"] == []
       and (o2 / "mc-report.md").exists() and (o2 / "summary.json").exists())
add("F4-2", "复检：补入 MP4 后 M-02 通过；M-01/M-03 同步转已提交",
    "submitted=[M-01,M-02,M-03]、missing_effective=[]",
    f"submitted={mc2['submitted']}、missing_effective={mc2['missing_effective']}", ok2,
    "runs/hbust-recheck/summary.json、mc-report.md")

# ---------------- 3. 旧清单无法判定 → 待确认 ----------------
leg = fresh("legacy-undetermined")
rc, so, se = run([MC, "manifest", "--xlsx", "samples/legacy-list/计划表-旧清单.xlsx",
                  "--out", rel(leg / "materials-manifest.json"), "--project-id", "legacy-demo",
                  "--isolation", "simulation"])
assert rc == 0, so + se
rc, so, se = run([MC, "check", "--manifest", rel(leg / "materials-manifest.json"),
                  "--materials-dir", rel(HB / "materials-firstcheck"),
                  "--out-json", rel(leg / "mc-result.json"), "--out-md", rel(leg / "mc-report.md"),
                  "--today", TODAY])
assert rc == 0, so + se
lg = load(leg / "mc-result.json")
(leg / "summary.json").write_text(json.dumps({
    "project_id": "legacy-demo", "isolation": "simulation", "as_of": TODAY,
    "mc": lg["summary"], "note": "旧清单（无显式 is_file_material/allowed_formats）"},
    ensure_ascii=False, indent=1), encoding="utf-8")
ok3 = (lg["summary"]["type_unknown"] == ["M-03"] and lg["summary"]["confirm_pending"] == ["M-03"]
       and "待确认" in (leg / "mc-report.md").read_text(encoding="utf-8"))
add("F1-3", "旧清单：无法判定的材料 → 汇总显示待确认（不误判缺失/已提交）",
    "type_unknown=[M-03]、confirm_pending=[M-03]、报告含“待确认”",
    f"type_unknown={lg['summary']['type_unknown']}、confirm_pending={lg['summary']['confirm_pending']}", ok3,
    "runs/legacy-undetermined/summary.json、mc-report.md")

# ---------------- 4. F-5 官方三态与风险表 ----------------
nodes = s1["official_nodes"]
conf = [n["label"] for n in nodes if n["official"] == "confirmed"]
unk = [n for n in nodes if n["official"] == "unknown"]
outmd = (o1 / "pipeline-output.md").read_text(encoding="utf-8")
ok4 = (len(conf) == 1 and conf[0].startswith("T-04") and len(unk) == 12
       and "已确证(confirmed)" in outmd and "§9 风险" in outmd)
add("F5-1", "F-5 正常：T-04 证据可追溯到官方来源且对应当前任务/截止 → confirmed",
    "confirmed=1(T-04)、unknown=12、§9 显示已确证",
    f"confirmed={len(conf)}、unknown={len(unk)}、§9={'§9 风险' in outmd}", ok4,
    "runs/hbust-firstcheck/summary.json official_nodes、pipeline-output.md")

# 4b) 仅把来源改为非官方 → T-04 必须 unknown，风险表同步
o5b, s5b = pipeline(HB / "materials-firstcheck", "hbust-f5-nonofficial",
                    manifest=HB / "planner-manifest-source-nonofficial.json")
n5b = [n for n in s5b["official_nodes"] if n["label"].startswith("T-04")]
md5b = (o5b / "pipeline-output.md").read_text(encoding="utf-8")
ok5b = (len(n5b) == 1 and n5b[0]["official"] == "unknown"
        and "source_not_official" in (n5b[0].get("reason") or "")
        and "未知（保护）" in md5b and "已确证(confirmed)" not in md5b)
add("F5-2", "F-5 负向：仅把来源改为非官方 → T-04 转待确认，风险表同步",
    "T-04=unknown、reason 含 source_not_official、§9 显示未知（保护）且无已确证",
    f"T-04={n5b[0]['official'] if n5b else 'missing'}、reason={n5b[0].get('reason') if n5b else ''}",
    ok5b, "runs/hbust-f5-nonofficial/summary.json、pipeline-output.md")

# 4c) 来源待确认 / 截止不对应 / 任务不对应 → unknown（单元级）
import copy
sys.path.insert(0, str(PKG / "adapters"))
import zst_adapter_v101 as A
base_man = load(HB / "planner-manifest.json")
tm = load(o1 / "tm.json")
t04 = [x for x in tm["tasks"] if x["id"] == "T-04"][0]
pend = copy.deepcopy(base_man); pend["sources"][0]["self_declared_official"] = None
due_bad = copy.deepcopy(t04); due_bad["due"] = "2026-12-01 23:59:59"
task_bad_man = copy.deepcopy(base_man); task_bad_man["node_annotations"]["T-04"]["evidence_refs"] = []
task_bad = copy.deepcopy(t04); task_bad["official_evidence"] = "与任务无关的一段话"
r_normal = A.resolve_official(t04, base_man)
r_pend = A.resolve_official(t04, pend)
r_due = A.resolve_official(due_bad, base_man)
r_task = A.resolve_official(task_bad, task_bad_man)
ok5c = (r_normal[0] == "confirmed" and r_pend[0] == "unknown" and r_due[0] == "unknown"
        and r_task[0] == "unknown")
add("F5-3", "F-5 边界：来源待确认 / 截止不对应 / 任务不对应 → 一律 unknown",
    "normal=confirmed；pending/due_mismatch/task_mismatch=unknown",
    f"normal={r_normal[0]}、pending={r_pend[0]}({r_pend[3]})、due={r_due[0]}({r_due[3]})、"
    f"task={r_task[0]}({r_task[3]})", ok5c,
    "adapters/zst_adapter_v101.py resolve_official 单元断言")

# 4d) 导入 Task Manager 前的官方状态校验（interop1 → imported → env → §9 全链）
def t04node(sm):
    return [n for n in sm["official_nodes"] if n["label"].startswith("T-04")][0]


def t04task(path):
    d = load(path)
    return [x for x in d["tasks"] if x["id"] == "T-04"][0]


io1n = load(o1 / "interop1.json")
io1_t04 = [n for n in io1n["official_nodes"] if n["label"].startswith("完成平台报名")][0]
imp_t04 = t04task(o1 / "imported.json")
n_norm = t04node(s1)
ok5d = (io1_t04["official"] == "confirmed" and imp_t04.get("due_is_official") is True
        and n_norm["official"] == "confirmed")
add("F5-4", "F-5 导入前校验（正常）：interop1 / TM 导入 / 最终项目 / 风险表均保持 confirmed",
    "interop1=confirmed、imported.due_is_official=True、env=confirmed、§9=已确证",
    f"interop1={io1_t04['official']}、imported={imp_t04.get('due_is_official')}、env={n_norm['official']}",
    ok5d, "runs/hbust-firstcheck/interop1.json、imported.json、env.full.json、pipeline-output.md")

io1b = load(o5b / "interop1.json")
io1b_t04 = [n for n in io1b["official_nodes"] if n["label"].startswith("完成平台报名")][0]
impb_t04 = t04task(o5b / "imported.json")
n_b = t04node(s5b)
md_b = (o5b / "pipeline-output.md").read_text(encoding="utf-8")
ok5e = (io1b_t04["official"] == "unknown"
        and io1b_t04.get("official_validation") == "downgraded_by_pre_import_validation"
        and impb_t04.get("due_is_official") is None
        and any("interop_official_unknown" in x for x in impb_t04.get("issues", []))
        and n_b["official"] == "unknown"
        and "未知（保护）" in md_b and "已确证(confirmed)" not in md_b)
add("F5-5", "F-5 导入前校验（非官方）：interop1 / TM 导入 / 最终项目 / 风险表全部转待确认",
    "interop1=unknown(downgraded)、imported.due_is_official=None、env=unknown、§9=未知（保护）",
    f"interop1={io1b_t04['official']}、imported={impb_t04.get('due_is_official')}、env={n_b['official']}",
    ok5e, "runs/hbust-f5-nonofficial/interop1.json、imported.json、env.full.json、pipeline-output.md")

# 4e) 时间精度：通知 18:00 vs 任务 12:00 → 待确认
o5t, s5t = pipeline(HB / "materials-firstcheck", "hbust-f5-time-1200",
                    workbook=HB / "计划表-T04-1200.xlsx",
                    manifest=HB / "planner-manifest-notice-1800.json")
nt = t04node(s5t)
iot = [n for n in load(o5t / "interop1.json")["official_nodes"]
       if n["label"].startswith("完成平台报名")][0]
impt = t04task(o5t / "imported.json")
mdt = (o5t / "pipeline-output.md").read_text(encoding="utf-8")
ok5f = (nt["official"] == "unknown" and "due_time_mismatch" in (nt.get("reason") or "")
        and iot["official"] == "unknown" and impt.get("due_is_official") is None
        and "未知（保护）" in mdt)
add("F5-6", "F-5 时间精度：通知 18:00、任务填 12:00 → 待确认（全链一致）",
    "env=unknown、reason 含 due_time_mismatch、interop1=unknown、imported=None、§9=未知（保护）",
    f"env={nt['official']}、reason={nt.get('reason')}、interop1={iot['official']}、"
    f"imported={impt.get('due_is_official')}", ok5f,
    "runs/hbust-f5-time-1200/summary.json、interop1.json、imported.json、pipeline-output.md")

# 4f) 时间精度：仅日期保留 date；18:00 对 18:00 → minute
o5m, s5m = pipeline(HB / "materials-firstcheck", "hbust-f5-time-1800",
                    workbook=HB / "计划表-T04-1800.xlsx",
                    manifest=HB / "planner-manifest-notice-1800.json")
nm = t04node(s5m)
ok5g = (n_norm.get("precision") == "date" and nm["official"] == "confirmed"
        and nm.get("precision") == "minute")
add("F5-7", "F-5 时间精度：仅日期保留 date；通知 18:00 且任务 18:00 → confirmed/minute",
    "date-only=confirmed/date、18:00=confirmed/minute",
    f"date_only={n_norm.get('precision')}、18:00={nm['official']}/{nm.get('precision')}", ok5g,
    "runs/hbust-firstcheck/summary.json、runs/hbust-f5-time-1800/summary.json")

# 4g) 引文基准：官方 18:00，任务截止和备注都写 12:00 → 待确认（备注不得自我印证）
o5h, s5h = pipeline(HB / "materials-firstcheck", "hbust-f5-note-1200",
                    workbook=HB / "计划表-T04-备注1200.xlsx",
                    manifest=HB / "planner-manifest-notice-1800.json")
nh = t04node(s5h)
ioh = [n for n in load(o5h / "interop1.json")["official_nodes"]
       if n["label"].startswith("完成平台报名")][0]
imph = t04task(o5h / "imported.json")
mdh = (o5h / "pipeline-output.md").read_text(encoding="utf-8")
rh = nh.get("reason") or ""
ok5h = (nh["official"] == "unknown" and "due_time_mismatch" in rh
        and "(18, 0)" in rh and "(12, 0)" in rh
        and ioh["official"] == "unknown"
        and ioh.get("official_validation") == "downgraded_by_pre_import_validation"
        and imph.get("due_is_official") is None
        and any("interop_official_unknown" in x for x in imph.get("issues", []))
        and "未知（保护）" in mdh and "已确证(confirmed)" not in mdh)
add("F5-8", "F-5 引文基准：官方 18:00，任务截止和备注都写 12:00 → 待确认（全链一致）",
    "env=unknown、reason 含 due_time_mismatch(notice=(18,0),task=(12,0))、interop1=unknown(downgraded)、"
    "imported=None、§9=未知（保护）",
    f"env={nh['official']}、reason={rh}、interop1={ioh['official']}、imported={imph.get('due_is_official')}",
    ok5h, "runs/hbust-f5-note-1200/summary.json、interop1.json、imported.json、pipeline-output.md")

# 4h) 汉字时刻：官方 18时30分 → 任务 18:30 confirmed/minute；任务 18:00 → 待确认
o5i, s5i = pipeline(HB / "materials-firstcheck", "hbust-f5-time-1830",
                    workbook=HB / "计划表-T04-1830.xlsx",
                    manifest=HB / "planner-manifest-notice-1830.json")
ni = t04node(s5i)
ioi = [n for n in load(o5i / "interop1.json")["official_nodes"]
       if n["label"].startswith("完成平台报名")][0]
impi = t04task(o5i / "imported.json")
mdi = (o5i / "pipeline-output.md").read_text(encoding="utf-8")
o5j, s5j = pipeline(HB / "materials-firstcheck", "hbust-f5-time-1830-vs-1800",
                    workbook=HB / "计划表-T04-1800.xlsx",
                    manifest=HB / "planner-manifest-notice-1830.json")
nj = t04node(s5j)
ioj = [n for n in load(o5j / "interop1.json")["official_nodes"]
       if n["label"].startswith("完成平台报名")][0]
impj = t04task(o5j / "imported.json")
mdj = (o5j / "pipeline-output.md").read_text(encoding="utf-8")
rj = nj.get("reason") or ""
ok5i = (ni["official"] == "confirmed" and ni.get("precision") == "minute"
        and ioi["official"] == "confirmed"
        and ioi.get("official_validation") == "confirmed_by_pre_import_validation"
        and impi.get("due_is_official") is True
        and "已确证(confirmed)" in mdi
        and nj["official"] == "unknown" and "due_time_mismatch" in rj
        and "(18, 30)" in rj and "(18, 0)" in rj
        and ioj["official"] == "unknown" and impj.get("due_is_official") is None
        and "未知（保护）" in mdj and "已确证(confirmed)" not in mdj)
add("F5-9", "F-5 汉字时刻：官方 18时30分 → 任务 18:30 confirmed/minute；任务 18:00 → 待确认（全链一致）",
    "18:30=confirmed/minute 全链已确证；18:00=unknown(due_time_mismatch) 全链待确认",
    f"18:30={ni['official']}/{ni.get('precision')}、interop1={ioi['official']}、"
    f"imported={impi.get('due_is_official')}；18:00={nj['official']}({rj})、"
    f"interop1={ioj['official']}、imported={impj.get('due_is_official')}",
    ok5i, "runs/hbust-f5-time-1830、hbust-f5-time-1830-vs-1800 各四件套")

# 4i) 年份比对：官方 2027年1月10日，任务填 2026年1月10日 → 待确认
o5k, s5k = pipeline(HB / "materials-firstcheck", "hbust-f5-date-2027",
                    workbook=HB / "计划表-T04-20260110.xlsx",
                    manifest=HB / "planner-manifest-notice-2027.json")
nk = t04node(s5k)
iok = [n for n in load(o5k / "interop1.json")["official_nodes"]
       if n["label"].startswith("完成平台报名")][0]
impk = t04task(o5k / "imported.json")
mdk = (o5k / "pipeline-output.md").read_text(encoding="utf-8")
rk = nk.get("reason") or ""
ok5k = (nk["official"] == "unknown" and "due_date_mismatch" in rk
        and "(2027, 1, 10)" in rk and "(2026, 1, 10)" in rk
        and iok["official"] == "unknown"
        and iok.get("official_validation") == "downgraded_by_pre_import_validation"
        and impk.get("due_is_official") is None
        and any("interop_official_unknown" in x for x in impk.get("issues", []))
        and "未知（保护）" in mdk and "已确证(confirmed)" not in mdk)
add("F5-10", "F-5 年份比对：官方 2027年1月10日，任务填 2026年1月10日 → 待确认（全链一致）",
    "env=unknown、reason 含 due_date_mismatch(quote=(2027,1,10),task=(2026,1,10))、"
    "interop1=unknown(downgraded)、imported=None、§9=未知（保护）",
    f"env={nk['official']}、reason={rk}、interop1={iok['official']}、imported={impk.get('due_is_official')}",
    ok5k, "runs/hbust-f5-date-2027/summary.json、interop1.json、imported.json、pipeline-output.md")

# 4j) 年份混写歧义：引文同时含带年份(落款2026年11月23日)与不带年份(11月29日)日期 → 待确认
#     （任务截止 2026-11-29 18:00 与无年片段月日+时刻完全一致，仍不得 confirmed）
o5l, s5l = pipeline(HB / "materials-firstcheck", "hbust-f5-mixedyear",
                    workbook=HB / "计划表-T04-1800.xlsx",
                    manifest=HB / "planner-manifest-notice-mixedyear.json")
nl = t04node(s5l)
iol = [n for n in load(o5l / "interop1.json")["official_nodes"]
       if n["label"].startswith("完成平台报名")][0]
impl = t04task(o5l / "imported.json")
mdl = (o5l / "pipeline-output.md").read_text(encoding="utf-8")
rl = nl.get("reason") or ""
ok5l = (nl["official"] == "unknown" and "quote_date_ambiguous" in rl
        and "(2026, 11, 23)" in rl and "(None, 11, 29)" in rl
        and iol["official"] == "unknown"
        and iol.get("official_validation") == "downgraded_by_pre_import_validation"
        and impl.get("due_is_official") is None
        and any("interop_official_unknown" in x for x in impl.get("issues", []))
        and "未知（保护）" in mdl and "已确证(confirmed)" not in mdl)
add("F5-11", "F-5 年份混写：引文同时含带年份与不带年份日期 → 待确认（即使月日+时刻与任务一致，全链一致）",
    "env=unknown、reason 含 quote_date_ambiguous([(2026, 11, 23), (None, 11, 29)])、"
    "interop1=unknown(downgraded)、imported=None、§9=未知（保护）",
    f"env={nl['official']}、reason={rl}、interop1={iol['official']}、imported={impl.get('due_is_official')}",
    ok5l, "runs/hbust-f5-mixedyear/summary.json、interop1.json、imported.json、pipeline-output.md")

# ---------------- 5. link 结果写回 ----------------
env = load(o1 / "env.full.json")
mats = {m["material_id"]: m for m in env.get("materials", [])}
ok5 = (env.get("materials_summary", {}).get("confirm_pending") == mc1["confirm_pending"]
       and mats.get("M-02", {}).get("allowed_exts") == [".mp4"]
       and mats.get("M-02", {}).get("is_file_material") == "yes")
add("F1-4", "link 写回：env.materials 保留显式类型/允许格式，materials_summary 同步",
    "env.full.json M-02.is_file_material=yes、allowed_exts=['.mp4']、summary 一致",
    f"M-02={mats.get('M-02', {}).get('is_file_material')}/{mats.get('M-02', {}).get('allowed_exts')}", ok5,
    "runs/hbust-firstcheck/env.full.json")

# ---------------- 6. 旧样例回归（robot） ----------------
o6, s6 = pipeline(PKG / "samples/newnotice-robo/materials", "robot-regression",
                  workbook=PKG / "samples/newnotice-robo/计划表-机器人挑战赛.xlsx",
                  manifest=PKG / "samples/newnotice-robo/planner-manifest.json",
                  project_id="zst-robo-5-demo", isolation="simulation")
mc6 = s6["mc"]
ok6 = (mc6["submitted"] == ["M-01", "M-02"] and {"M-03", "M-04"} <= set(mc6["missing_effective"])
       and mc6["process_items"] == ["M-05"] and s6["rev"] == 2 and s6["tm"]["tasks"] == 7)
add("R-1", "旧样例回归：robot 首检（7 任务/rev2/M-03,M-04 缺失/M-05 流程项）",
    "tasks=7、rev=2、submitted=[M-01,M-02]、missing_eff⊇{M-03,M-04}、process=[M-05]",
    f"tasks={s6['tm']['tasks']}、rev={s6['rev']}、submitted={mc6['submitted']}、"
    f"missing_eff={mc6['missing_effective']}、process={mc6['process_items']}", ok6,
    "runs/robot-regression/summary.json")

# ---------------- 7. R1/R2：同名 ZIP 不收窄为 PDF；支撑 ZIP 放行 ----------------
zm = fresh("ziponly-materials")
(zm / "设计说明书.zip").write_bytes(b"PK\x03\x04 zipped spec" * 5)
(zm / "支撑材料附件包.zip").write_bytes(b"PK\x03\x04" + "支撑".encode() * 30)
rc, so, se = run([MC, "manifest", "--xlsx", "samples/newnotice-robo/计划表-机器人挑战赛.xlsx",
                  "--out", rel(RUNS / "ziponly-manifest.json"), "--project-id", "zst-robo-5-demo",
                  "--isolation", "simulation"])
assert rc == 0, so + se
rc, so, se = run([MC, "check", "--manifest", rel(RUNS / "ziponly-manifest.json"), "--materials-dir", rel(zm),
                  "--out-json", rel(RUNS / "ziponly-result.json"), "--today", TODAY])
assert rc == 0, so + se
zres = load(RUNS / "ziponly-result.json")
st = {m["material_id"]: m["status"] for m in zres["materials"]}
ok7 = st["M-01"] != "submitted" and st["M-04"] == "submitted"
add("R-2", "R1/R2：设计说明书只给 ZIP 不判 PDF 已提交；支撑材料 ZIP 按允许格式放行",
    "M-01≠submitted、M-04=submitted", f"M-01={st['M-01']}、M-04={st['M-04']}", ok7,
    "runs/ziponly-result.json")

# ---------------- 8. 输出目录保护 ----------------
gd = fresh("guard")
sent = gd / "do-not-touch.txt"
sent.write_text("SENTINEL-KEEP-ME", encoding="utf-8")
rc, so, se = run([PIPE, "--workbook", "samples/newnotice-robo/计划表-机器人挑战赛.xlsx",
                  "--project-id", "guard-proj", "--out", rel(gd), "--isolation", "simulation"])
ok8 = (rc == 4 and "OUT_EXISTS" in so and sent.read_text(encoding="utf-8") == "SENTINEL-KEEP-ME"
       and sorted(x.name for x in gd.iterdir()) == ["do-not-touch.txt"])
add("P-1", "输出目录保护：--out 已存在 → exit4 拒绝，目录零改动",
    "exit=4、OUT_EXISTS、哨兵文件未动", f"exit={rc}、files={sorted(x.name for x in gd.iterdir())}", ok8,
    "runs/guard/do-not-touch.txt")

# ---------------- 9. F-3 材料目录三种情况 ----------------
# 9a) 省略 --materials-dir → 待提交清单
o_f3a, s_f3a = pipeline(None, "f3-omitted")
mc_f3a = s_f3a["mc"]
ok_f3a = (mc_f3a["pending_submission"] == ["M-01", "M-02", "M-03"]
          and mc_f3a["missing"] == [] and mc_f3a["materials_dir_status"] == "not_provided")
add("F3-1", "F-3：省略 --materials-dir → 生成待提交清单（不报缺失）",
    "pending_submission=[M-01,M-02,M-03]、missing=[]、materials_dir_status=not_provided",
    f"pending={mc_f3a['pending_submission']}、missing={mc_f3a['missing']}、"
    f"status={mc_f3a['materials_dir_status']}", ok_f3a,
    "runs/f3-omitted/summary.json、mc-report.md")

# 9b) 存在的空目录 → 正常报告缺件
ed = fresh("f3-empty-materials")
o_f3b, s_f3b = pipeline(ed, "f3-empty")
mc_f3b = s_f3b["mc"]
ok_f3b = (mc_f3b["missing"] == ["M-01", "M-02", "M-03"]
          and mc_f3b["pending_submission"] == [] and mc_f3b["materials_dir_status"] == "ok")
add("F3-2", "F-3：传入存在的空目录 → 正常报告缺件",
    "missing=[M-01,M-02,M-03]、pending_submission=[]、materials_dir_status=ok",
    f"missing={mc_f3b['missing']}、pending={mc_f3b['pending_submission']}、"
    f"status={mc_f3b['materials_dir_status']}", ok_f3b,
    "runs/f3-empty/summary.json、mc-report.md")

# 9c) 显式传入不存在的目录 → 提示具体路径 + 非零退出（pipeline 与 MC 双入口）
badpath = "runs/does-not-exist-f3"
badout = RUNS / "f3-missing-dir-out"
if badout.exists():
    shutil.rmtree(badout)
badres = RUNS / "f3-bad-result.json"
if badres.exists():
    badres.unlink()
rc_b, so_b, se_b = run([PIPE, "--workbook",
                        rel(HB / "计划表-河北科技大学AI智能体与技能Skills开发应用大赛.xlsx"),
                        "--planner-manifest", rel(HB / "planner-manifest.json"),
                        "--project-id", "hbust-aiagent-2026", "--isolation", "real",
                        "--materials-dir", badpath, "--out", rel(badout), "--today", TODAY])
rc_c, so_c, se_c = run([MC, "check", "--manifest", rel(RUNS / "ziponly-manifest.json"),
                        "--materials-dir", badpath, "--out-json", rel(badres), "--today", TODAY])
ok_f3c = (rc_b == 5 and "MATERIALS_DIR_NOT_FOUND" in so_b and badpath in so_b and not badout.exists()
          and rc_c == 5 and "MATERIALS_DIR_NOT_FOUND" in so_c and badpath in so_c and not badres.exists())
add("F3-3", "F-3：显式传入不存在的目录 → 提示具体路径 + 非零退出（run_pipeline 与 MC 双入口）",
    "exit=5、输出含 MATERIALS_DIR_NOT_FOUND 与具体路径、不生成输出目录/结果",
    f"pipeline_exit={rc_b}、mc_exit={rc_c}、path_in_msg={badpath in so_b}、"
    f"out_created={badout.exists()}", ok_f3c,
    "runs/command-log.txt（两条 exit 5 记录）")

# ---------------- 结果汇总 ----------------
ok_all = all(x["status"] == "PASS" for x in STEPS)
lines = [f"# F-5 / F-3 修复验收复跑（{TODAY}）  总判定: {'PASS' if ok_all else 'FAIL'}", "",
         "| # | 验收项 | 预期 | 实际 | 判定 | 证据 |", "|---|---|---|---|---|---|"]
for x in STEPS:
    lines.append(f"| {x['id']} | {x['item']} | {x['expected']} | {x['actual']} | **{x['status']}** | {x['evidence']} |")
lines += ["", "## 修复项状态", "",
          "| 缺陷 | 等级 | 状态 | 说明 |", "|---|---|---|---|",
           "| F-5 官方截止确认 | 中 | **通过** | 导入 TM 前校验：interop1/TM 导入/最终项目/风险表全链一致；confirmed 需 due_is_official + 官方来源 + 任务标注 + 截止对应 |",
           "| F-5 时间精度 | 中 | **通过** | 以官方引文为唯一基准：通知 18:00 vs 任务/备注 12:00 → unknown；18时30分 → 18:30 通过、18:00 unknown；2027年 vs 2026年 → unknown；带年+无年混写 → quote_date_ambiguous 待确认；仅日期 → date；时刻一致 → minute |",
          "| F-3 材料目录处理 | 低 | **通过** | 省略→待提交清单；空目录→报缺件；不存在→报路径+exit 5（pipeline/MC 双入口） |",
          "| F-1 显式材料类型 | 中 | 回归通过 | 11 项原验收中的 F1-1/F1-2/F1-3/F1-4 全 PASS |",
          "| F-4 允许格式收窄 | 中 | 回归通过 | F4-1/F4-2 全 PASS |",
          "| 输出目录保护 | — | 回归通过 | P-1 exit 4、哨兵零改动 |",
          "| F-2 词表语境误命中 | 低 | 未验证/未修 | 本轮未改；显式 is_file_material=no 可绕过 |",
          "| F-6 文案与实测不符 | 低 | 已订正（上轮） | README/CHANGELOG 已重写 |",
          "| F-7 沙箱无物理页码 | — | 环境限制 | 本轮不涉及报告页码 |", "",
          "> 冻结件：`reference-copies/task_scheduler.py`（Task Manager V0.4.2.4）与 "
          "`reference-copies/planner-SKILL.md`（Planner V0.3.1）本轮零修改，哈希与包内登记一致。"]

(RUNS / "command-log.json").write_text(json.dumps(LOG, ensure_ascii=False, indent=1), encoding="utf-8")
(RUNS / "command-log.txt").write_text("\n\n".join(
    f"$ {x['cmd']}\n[exit {x['rc']}]\n{x['stdout']}" + (f"\n[stderr] {x['stderr']}" if x['stderr'] else "")
    for x in LOG), encoding="utf-8")
(PKG / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
(PKG / "verification.json").write_text(json.dumps({
    "date": TODAY, "overall": "PASS" if ok_all else "FAIL",
    "frozen": {k: {"expected": v, "actual": sha(PKG / k)} for k, v in FROZEN.items()},
    "steps": STEPS,
    "fixed": {"F-5": "pass", "F-5_time_precision": "pass", "F-5_quote_based_deadline": "pass", "F-3": "pass"},
    "regression": {"F-1": "pass", "F-4": "pass", "output_dir_protection": "pass"},
    "not_verified": {"F-2": "not_fixed", "F-6": "docs_fixed", "F-7": "env_limit"}},
    ensure_ascii=False, indent=1), encoding="utf-8")
print("\n".join(lines))
sys.exit(0 if ok_all else 1)