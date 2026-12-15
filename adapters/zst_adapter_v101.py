#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ZST-JS/1.0.1 适配层（独立实现；V1.0 adapter 原样保留）。
新增：canonical changelog 链、task_id 归一+L7、R2 短路顺序+divergent 双保存/裁决、
     planner 快照 v101（三段日期+confidence+computed=false 掩码）。
两冻结技能源码零依赖修改，仅以子进程只读调用。"""
import hashlib, json, re
from datetime import datetime


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), default=str)


def canon_sha(obj):
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


GENESIS = "GENESIS"
OPS = {"create", "update", "import", "export", "conflict", "demote",
       "promote_reject", "diverge", "adjudicate"}


# ---------------- changelog ----------------
def cl_append(changelog, *, actor, op, entity, field=None, old=None, new=None,
              rationale="", evidence=None, base_revision=None, conflict=None):
    assert op in OPS, f"非法 op: {op}"
    prev = changelog[-1]["chain_hash"] if changelog else GENESIS
    entry = {"crl_rev": len(changelog) + 1, "ts": datetime.now().isoformat(timespec="seconds"),
             "actor": actor, "op": op, "entity": entity, "field": field,
             "old": canonical(old) if isinstance(old, (dict, list)) else (None if old is None else str(old)),
             "new": canonical(new) if isinstance(new, (dict, list)) else (None if new is None else str(new)),
             "rationale": rationale, "evidence_refs": list(evidence or []),
             "base_revision": base_revision, "joint_conflict_ref": conflict,
             "prev_link": prev}
    entry["chain_hash"] = canon_sha(entry)
    changelog.append(entry)
    return entry["chain_hash"]


def cl_verify(changelog):
    """返回 (ok, errors)。"""
    errs, prev = [], GENESIS
    for c in changelog:
        if c.get("prev_link") != prev:
            errs.append(f"chain break @crl{c.get('crl_rev')}")
            return False, errs
        body = {k: v for k, v in c.items() if k != "chain_hash"}
        if canon_sha(body) != c.get("chain_hash"):
            errs.append(f"content tampered @crl{c.get('crl_rev')}")
        prev = c["chain_hash"]
    return not errs, errs


# ---------------- task_id ----------------
def normalize_task_id(raw):
    """T01/T-01/t_1/01/1 → T-01（两位起，保留更宽位宽）；无数字 → X-hash。"""
    s = str(raw).strip()
    m = re.search(r"(\d+)", s)
    if m:
        n = int(m.group(1))
        width = max(2, len(m.group(1)))
        return f"T-{n:0{width}d}", s
    return "X-" + hashlib.sha1(s.encode("utf-8")).hexdigest()[:4], s


# ---------------- 官方三态（F-5） ----------------
# 比对基准：只认对应任务的官方引文（evidence.quote），先解析日期和时刻，
# 再按原文精度逐项比对；任务的 official_evidence/备注文本不参与日期、时刻解析，
# 避免任务侧笔误自我印证。出现歧义（引文含多个不同日期/时刻）或不一致 → unknown。
_DATE_FULL_RE = r"\d{4}\s*[-/年.]\s*\d{1,2}\s*[-/月.]\s*\d{1,2}\s*日?"


def _parse_quote_dates(text):
    """从官方引文解析日期，返回 [(年份|None, 月, 日)]。
    支持 YYYY-MM-DD / YYYY/MM/DD / YYYY年M月D日（有年）与 M月D日（无年，年份需另行锚定）。"""
    t = text or ""
    out = []
    for m in re.finditer(r"(\d{4})\s*[-/年.]\s*(\d{1,2})\s*[-/月.]\s*(\d{1,2})\s*日?", t):
        out.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    rest = re.sub(_DATE_FULL_RE, " ", t)   # 先剔除带年日期，避免 “2026-11-23” 再被拆成无年片段
    for m in re.finditer(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", rest):
        out.append((None, int(m.group(1)), int(m.group(2))))
    return out


def _sort_dates(ds):
    """日期排序（年份可能为 None：有年在先，无年在后；不可用 sorted() 直比）。"""
    return sorted(ds, key=lambda d: (d[0] is None, d[0] or 0, d[1], d[2]))


def _parse_quote_times(text):
    """从官方引文解析时刻，返回 [(时, 分)]。
    支持 18:00 / 18：00 / 18时30分 / 18点30分 / 18点半 / 18时 / 18点，
    以及“下午 6 点”“上午 6:00”等 12 小时制写法（下午/晚上 → +12）。"""
    t = text or ""
    out = []
    pat = r"(?:(上午|下午|晚上|傍晚|中午|凌晨|早上)\s*)?(\d{1,2})\s*(?:[:：]\s*(\d{2})|[时点]\s*(?:(\d{1,2})\s*分|半)?)"
    for m in re.finditer(pat, t):
        period = m.group(1) or ""
        h = int(m.group(2))
        mi = 30 if re.search(r"[时点]\s*半", m.group(0)) else int(m.group(3) or m.group(4) or 0)
        if period in ("下午", "晚上", "傍晚") and h < 12:
            h += 12
        elif period == "中午" and h < 11:
            h += 12
        elif period in ("凌晨", "早上", "上午") and h == 12:
            h = 0
        out.append((h % 24, mi))
    return out


def _due_ymd(due):
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(due or ""))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def _due_time(due):
    m = re.search(r"\d{4}-\d{2}-\d{2}[ T](\d{1,2}):(\d{2})", str(due or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _quote_candidate(quote, year_anchor=None):
    """解析引文中的唯一候选截止（日期+可选时刻）。

    返回 (candidate|None, reason)。candidate = {"ymd": (y,m,d), "time": (h,mi)|None}。
    引文含多个不同日期/时刻、年份无法锚定 → None + 原因（fail-safe → 待确认）。"""
    qdates = set(_parse_quote_dates(quote))
    if not qdates:
        return None, "quote_date_unparsable"
    if len(qdates) > 1:
        return None, f"quote_date_ambiguous({[tuple(d) for d in _sort_dates(qdates)]})"
    qd = next(iter(qdates))
    if qd[0] is None:
        if year_anchor is None:
            return None, "quote_year_unconfirmed"
        if year_anchor == "ambiguous":
            return None, "quote_year_ambiguous"
        qd = (int(year_anchor), qd[1], qd[2])
    qtimes = set(_parse_quote_times(quote))
    if len(qtimes) > 1:
        return None, f"quote_time_ambiguous({sorted(qtimes)})"
    qt = next(iter(qtimes)) if qtimes else None
    return {"ymd": qd, "time": qt}, "ok"


def _match_quote_deadline(quote, due, year_anchor=None):
    """以官方引文为唯一基准与任务截止日期逐项比对（先看日期，再看时刻）。
    year_anchor：引文只写月日时，用同来源其他证据中唯一明确的年份锚定；
                 无锚定/多锚定 → unknown（不拿分析日期或任务年份反推）。
    返回 (ok, reason, precision)；ok=False 表示不一致或存在歧义（fail-safe → unknown）。
    precision：引文只写日期 → date；引文写到时刻且命中 → minute。"""
    ymd = _due_ymd(due)
    if ymd is None:
        return False, "due_unparsable", "unknown"
    cand, reason = _quote_candidate(quote, year_anchor)
    if cand is None:
        return False, reason, "unknown"
    qd = cand["ymd"]
    if qd[1] != ymd[1] or qd[2] != ymd[2] or qd[0] != ymd[0]:
        return False, f"due_date_mismatch(quote={qd},task={ymd})", "unknown"
    qt = cand["time"]
    if qt is None:
        return True, "ok", "date"
    dt = _due_time(due)
    if dt is None or dt != qt:
        return False, f"due_time_mismatch(notice={qt},task={dt})", "unknown"
    return True, "ok", "minute"


def _source_read_ok(src):
    """来源是否已实际读取；无读取记录 / 显式 not_read / 空 range → False。

    证据确认必须建立在“原件确已读取”之上：旧登记缺 read_status 时不再默认放行，
    保持待确认（fail-safe）。"""
    if "read_status" not in src:
        return False
    rs = src.get("read_status")
    if rs is None:
        return False
    if isinstance(rs, str):
        return rs.strip().lower() not in ("", "not_read", "unread", "未读取", "failed", "失败")
    if isinstance(rs, dict):
        if rs.get("read") is False or rs.get("status") in ("not_read", "unread", "未读取"):
            return False
        rng = str(rs.get("range") or "").strip()
        if not rng or re.match(r"^(not_read|unread|未读取|failed|失败)", rng, re.I):
            return False
        return True
    return False


# 截止措辞：必须出现“截止/截至/结束/日(号)前/之前/以前”等明确语义。
# 仅出现“开放/开始/启动”或“宣讲/培训/举行”等活动描述，不能当截止证据。
_DEADLINE_CUE = re.compile(
    r"截止|截至|deadline|due\b|结束|"
    r"(?:日|号)\s*前|之前|以前", re.I)
# 任务/证据主题词表：用于区分“报名截止 / 作品材料提交截止 / 答辩截止”等事项。
# 同一日期但主题不同，不得互相作为截止证据。
_TOPIC_GROUPS = (
    ("报名", {"报名", "注册", "申报", "填报", "填写"}),
    ("提交", {"提交", "上传", "报送", "递交", "交稿", "作品材料", "材料提交", "作品提交", "作品文件"}),
    ("答辩", {"答辩"}),
    ("评审", {"评审", "评阅", "打分"}),
    ("缴费", {"缴费", "支付", "付款"}),
    ("确认", {"确认", "承诺书"}),
)


def _topics_of(text):
    """返回文本命中的事项集合（可能为空）。"""
    text = text or ""
    return {key for key, words in _TOPIC_GROUPS if any(w in text for w in words)}


def _quote_is_deadline(q):
    """引文是否在说“截止”。

    必须出现明确截止措辞；只写开放/开始/启动或只描述宣讲、培训、举行等活动，
    都不能作为截止证据（即使日期与任务截止相同）。"""
    return bool(_DEADLINE_CUE.search(q or ""))


def _quote_topic_ok(task_name, q):
    """引文是否对应当前任务事项。

    任务名和引文都能识别出事项时，两者必须有交集；例如任务为“报名”，
    引文只写“作品材料提交截止”，即使日期相同也判为串事项。
    引文没有可识别事项时不因主题缺失误杀，交由日期/任务匹配继续判断。"""
    ttopics = _topics_of(task_name)
    qtopics = _topics_of(q)
    if ttopics and qtopics and not (ttopics & qtopics):
        return False
    return True


_CORRECTION_CUE = re.compile(r"更正|作废|以此为准|替代|取代|取消|修订|勘误", re.I)
_VOID_STATUS = {"void", "superseded", "corrected", "作废", "已作废", "失效", "已失效"}


def _evidence_correction_marker(e):
    """证据是否明确声明更正/作废（用于冲突时区分“旧值+更正”与“两个并列值”）。"""
    status = str(e.get("status") or "").strip().lower()
    if status in _VOID_STATUS:
        return True
    if e.get("supersedes") or e.get("corrects") or e.get("superseded_by"):
        return True
    return bool(_CORRECTION_CUE.search(e.get("quote", "") or ""))


def _candidate_brief(c):
    return {"evidence_id": c["evidence_id"], "source_id": c["source_id"],
            "source_ref": c.get("source_ref", ""), "locator": c.get("locator", ""),
            "quote": c.get("quote", ""), "date": c["ymd"],
            "time": list(c["time"]) if c.get("time") else None}


def _conflict_reason(candidates):
    dates = sorted({c["ymd"] for c in candidates})
    ids = [c["evidence_id"] for c in candidates]
    return f"official_evidence_conflict(dates={dates},evidence={ids})"


def resolve_official_ex(t, manifest):
    """严格解析官方截止，并返回候选证据明细。

    返回 (official, evidence_refs, official_evidence_text, reason, precision, candidates)。
    - 同一任务的多条适用证据若给出不同日期/时刻，且没有明确更正/作废说明 →
      一律 unknown（不因 Excel 填了其中某一天而确认）；
    - 候选明细含 evidence_id/source_id/source_ref/locator/quote/date/time，供报告列出。
    """
    if t.get("due_is_official") is not True:
        return "unknown", [], t.get("official_evidence") or "", "due_is_official_not_true", "unknown", []
    txt = t.get("official_evidence") or ""
    due = t.get("due") or t.get("due_raw") or ""
    if not due:
        return "unknown", [], txt, "due_missing", "unknown", []
    ann = (manifest.get("node_annotations") or {}).get(t.get("id"), {})
    ann_refs = set(ann.get("evidence_refs") or [])
    src_by = {s.get("source_id"): s for s in manifest.get("sources", [])}
    candidates, reasons = [], []
    for e in manifest.get("evidence", []):
        eid = e.get("evidence_id")
        if ann_refs and eid not in ann_refs:
            continue
        src = src_by.get(e.get("source_id")) or {}
        if src.get("self_declared_official") is not True:
            reasons.append(f"{eid}:source_not_official({src.get('self_declared_official')})")
            continue
        if not _source_read_ok(src):
            reasons.append(f"{eid}:source_not_read")
            continue
        q = e.get("quote", "") or ""
        if not _quote_is_deadline(q):
            reasons.append(f"{eid}:quote_not_deadline")
            continue
        if not _quote_topic_ok(t.get("name", ""), q):
            reasons.append(f"{eid}:quote_topic_mismatch")
            continue
        segs = [x.strip() for x in re.split(r"…+|\.\.\.+", q) if len(x.strip()) >= 8]
        quote_hit = any(seg in txt for seg in segs)
        task_ok = True if ann_refs else quote_hit
        if not task_ok:
            reasons.append(f"{eid}:task_mismatch")
            continue
        cand, creason = _quote_candidate(q, _source_year_anchor(manifest, e.get("source_id")))
        if cand is None:
            reasons.append(f"{eid}:{creason}")
            continue
        candidates.append({"evidence_id": eid, "source_id": e.get("source_id"),
                           "source_ref": src.get("ref", ""), "locator": e.get("locator", ""),
                           "quote": q, "ymd": cand["ymd"], "time": cand["time"],
                           "_marker": _evidence_correction_marker(e)})
    if not candidates:
        return "unknown", [], txt, ";".join(reasons[:4]) or "no_matching_official_evidence", "unknown", []

    dates = {c["ymd"] for c in candidates}
    times = {c["time"] for c in candidates if c["time"] is not None}
    conflict = len(dates) > 1 or len(times) > 1
    if conflict:
        has_marker = any(c["_marker"] for c in candidates)
        if not has_marker:
            return ("unknown", [], txt, _conflict_reason(candidates), "unknown",
                    [_candidate_brief(c) for c in candidates])
        # 有明确更正/作废说明：先剔除标记为作废的证据，再看是否仍有冲突。
        kept = [c for c in candidates if not c["_marker"]]
        if kept:
            candidates = kept
            dates = {c["ymd"] for c in candidates}
            times = {c["time"] for c in candidates if c["time"] is not None}
            conflict = len(dates) > 1 or len(times) > 1
        if conflict:
            return ("unknown", [], txt, _conflict_reason(candidates), "unknown",
                    [_candidate_brief(c) for c in candidates])

    ymd = _due_ymd(due)
    if ymd is None:
        return "unknown", [], txt, "due_unparsable", "unknown", [_candidate_brief(c) for c in candidates]
    qd = next(iter(dates))
    if qd[1] != ymd[1] or qd[2] != ymd[2] or qd[0] != ymd[0]:
        return ("unknown", [], txt, f"due_date_mismatch(quote={qd},task={ymd})", "unknown",
                [_candidate_brief(c) for c in candidates])
    qt = next(iter(times)) if times else None
    precision = "date"
    if qt is not None:
        dt = _due_time(due)
        if dt is None or dt != qt:
            return ("unknown", [], txt, f"due_time_mismatch(notice={qt},task={dt})", "unknown",
                    [_candidate_brief(c) for c in candidates])
        precision = "minute"
    refs = [c["evidence_id"] for c in candidates]
    return "confirmed", refs, txt, "ok", precision, [_candidate_brief(c) for c in candidates]


def resolve_official(t, manifest):
    """兼容入口：返回 (official, evidence_refs, official_evidence_text, reason, precision)。"""
    official, refs, txt, reason, precision, _ = resolve_official_ex(t, manifest)
    return official, refs, txt, reason, precision


def _source_year_anchor(manifest, source_id):
    """同来源其他证据中唯一明确的年份；0 个→None，多个→ambiguous。"""
    years = set()
    for e in manifest.get("evidence", []):
        if e.get("source_id") != source_id:
            continue
        for y, _, _ in _parse_quote_dates(e.get("quote", "") or ""):
            if y is not None:
                years.add(int(y))
    if not years:
        return None
    if len(years) > 1:
        return "ambiguous"
    return next(iter(years))


# ---------------- 信封与 lint ----------------
def build_envelope(project_id, isolation, manifest, tm_summary, tm_tasks, simulated=False):
    cl = []
    env = {"standard": "zst-js/1.0.1", "profile": ["zst-interop/1"], "project_id": project_id,
           "isolation": isolation, "simulated": bool(simulated),
           "competition": manifest.get("competition", {}),
           "sources": manifest["sources"], "evidence": manifest["evidence"],
           "official_nodes": [], "tasks": [], "projections": {},
           "joint_conflicts": [], "conflict_branches": [], "changelog": cl,
           "_field_ledger": {}}
    for i, t in enumerate(tm_tasks):
        canon, raw = normalize_task_id(t["id"])
        if t.get("due"):
            official, erefs, etext, oreason, oprec, ocands = resolve_official_ex(t, manifest)
            sim_downgraded = False
            if simulated and official == "confirmed":
                # 模拟/演练运行不得产出正式的官方截止结论；保留证据引用便于追溯。
                official, sim_downgraded = "unknown", True
                oreason = "simulation_no_formal_conclusion" + (f";{oreason}" if oreason else "")
                oprec = "unknown"
            elif simulated and not str(oreason).startswith("simulation_no_formal_conclusion"):
                oreason = "simulation_no_formal_conclusion" + (f";{oreason}" if oreason else "")
                oprec = "unknown"
            env["official_nodes"].append({
                "node_id": f"N{i+1:02d}", "label": f"{canon} {t['name'][:14]}", "official": official,
                "time_raw": t.get("due_raw", ""), "time_normalized": t.get("due", ""),
                "time_bound": t.get("due_bound", ""), "precision": t.get("due_precision"),
                "evidence_refs": erefs, "conflict_refs": [],
                "official_source": ("task_scheduler.due_is_official"
                                    if t.get("due_is_official") is not None else None),
                "official_evidence_text": etext, "official_reason": oreason,
                "official_precision": oprec, "simulation_downgraded": sim_downgraded,
                "official_candidates": ocands})
            nid = env["official_nodes"][-1]["node_id"]
        else:
            nid = None
        env["tasks"].append({"task_id": canon, "raw_task_id": raw, "name": t.get("name", ""),
                             "deps": t.get("deps", []), "planned_start": t.get("start", ""),
                             "planned_due": t.get("due", ""),
                             "official_node_ref": [nid] if nid else [],
                             "material_ref": t.get("material_ref", []), "risk_ref": t.get("risk_ref", []),
                             "c_refs": t.get("c_refs", []),
                             "user": {"status_user": t.get("status_user"),
                                      "progress_user": t.get("progress_user"), "owner": t.get("owner"),
                                      "actual_start": t.get("actual_start"),
                                      "actual_finish": t.get("actual_finish"),
                                      "remaining_days_user": t.get("remaining_days_user")},
                             "schedule": tm_summary["per_task"].get(t["id"], {})})
    ann = manifest.get("node_annotations", {})
    for t in env["tasks"]:
        if t["task_id"] in ann:
            n = next((x for x in env["official_nodes"] if x["label"].startswith(t["task_id"] + " ")), None)
            if n is None:
                cl_append(cl, actor="adapter", op="conflict", entity=f"task:{t['task_id']}",
                          base_revision=1, rationale="annotation 指向无截止任务：证据挂 node 不成立，保留在 task.c_refs 侧记")
                t.setdefault("c_refs", []).extend(ann[t["task_id"]].get("conflict_refs", []))
                t.setdefault("risk_ref", []).extend(ann[t["task_id"]].get("evidence_refs", []))
                continue
            if ann[t["task_id"]].get("evidence_refs"):
                n["evidence_refs"] = ann[t["task_id"]]["evidence_refs"]
            if ann[t["task_id"]].get("conflict_refs"):
                n["conflict_refs"] = ann[t["task_id"]]["conflict_refs"]
    ov = tm_summary["overall_projection"]
    env["projections"] = {"level": ov["level"], "note": ov["note"],
                          "base_finish": tm_summary.get("project_finish"),
                          "dynamic_finish": tm_summary.get("project_finish_dynamic"),
                          "unknown_tasks": [x["task"] if isinstance(x, dict) else x for x in ov.get("excluded", [])]}
    env["revision"] = {"project_rev": 1, "per_skill": [], "captured_at": datetime.now().isoformat(timespec="seconds")}
    for sk in ("campus-competition-planner", "campus-task-manager"):
        env["revision"]["per_skill"].append({"skill": sk, "skill_version": "0.3.1" if "planner" in sk else "0.4.2.4",
                                             "rev": 1, "payload_sha256": scope_hash(env, sk),
                                             "captured_at": env["revision"]["captured_at"]})
    cl_append(cl, actor="adapter@js1.0.1", op="create", entity=f"project:{project_id}",
              rationale="JS 1.0.1 envelope init", base_revision=0)
    return env


def scope_hash(env, skill):
    scope = canonical(_scope(env, skill))
    return hashlib.sha256(scope.encode("utf-8")).hexdigest()


def _scope(env, sk):
    if "planner" in sk:
        return {k: env.get(k) for k in ("sources", "evidence", "official_nodes", "competition", "project_id")}
    return {"tasks_schedule": {t["task_id"]: t.get("schedule") for t in env["tasks"]},
            "projections": env["projections"]}


def lint(env):
    errs = []
    if env.get("standard") != "zst-js/1.0.1":
        errs.append("L1 standard")
    if not env.get("project_id"):
        errs.append("L1 project_id")
    sids = {s["source_id"] for s in env.get("sources", [])}
    eids = {e["evidence_id"] for e in env.get("evidence", [])}
    for e in env.get("evidence", []):
        if e.get("source_id") not in sids or not e.get("locator") or not e.get("quote"):
            errs.append(f"L2 {e['evidence_id']}")
    canon_ids = [normalize_task_id(t.get("raw_task_id", t["task_id"]))[0] for t in env.get("tasks", [])]
    dups = {c for c in canon_ids if canon_ids.count(c) > 1}
    if dups:
        errs.append(f"L7 task_id 归一重复 {sorted(dups)} → JT-DUP 整包拒收")
    for t in env.get("tasks", []):
        if "raw_task_id" not in t:
            errs.append(f"L7 {t['task_id']} 缺 raw_task_id")
    ok, cerr = cl_verify(env.get("changelog", []))
    if not ok:
        errs += ["L6 " + x for x in cerr]
    bids = [b["branch_id"] for b in env.get("conflict_branches", [])]
    if len(bids) != len(set(bids)):
        errs.append("L8 branch_id 重复")
    for j in env.get("joint_conflicts", []):
        if j.get("state") not in {"open", "held", "adjudicated", "rejected"}:
            errs.append(f"L8 {j['j_id']} state 非法")
    return errs


# ---------------- 合并（R2 短路顺序） ----------------
OWNERSHIP = {"campus-competition-planner": {"sources", "evidence", "official_nodes", "competition"},
             "campus-task-manager": {"tasks_schedule", "projections"},
             "user": {"status_user", "progress_user", "owner", "materials"}}


def _touch_ledger(state, field, actor, value, rev):
    state["_field_ledger"][field] = {"rev": rev, "actor": actor, "value_sha": canon_sha(value)}


def apply_incoming(state, incoming, actor, branch_seq=[0]):
    cl = state["changelog"]
    if incoming.get("project_id") != state["project_id"]:
        _new_conflict(state, "identity", "rejected", {"incoming": incoming.get("project_id")})
        cl_append(cl, actor=actor, op="conflict", entity="project", rationale="identity reject")
        return state, [{"kind": "identity"}]
    irv = incoming.get("revision", {}).get("project_rev", 1)
    lrv = state["revision"]["project_rev"]
    if irv < lrv:
        _new_conflict(state, "stale_base", "rejected", {"incoming": irv, "local": lrv})
        cl_append(cl, actor=actor, op="conflict", entity="project", base_revision=lrv,
                  rationale=f"stale {irv}<{lrv}")
        return state, [{"kind": "stale_base"}]
    if irv > lrv:
        _new_conflict(state, "out_of_date_local", "held", {"incoming": irv, "local": lrv})
        cl_append(cl, actor=actor, op="conflict", entity="project", base_revision=lrv,
                  rationale="local stale: resync required")
        return state, [{"kind": "out_of_date_local"}]
    # equality
    conflicts = []
    own = OWNERSHIP.get(actor, set())
    changed = [f for f in incoming.get("_changed_fields", [])]
    viol = sorted(set(changed) - own)
    if viol:
        jcv = _new_conflict(state, "ownership", "rejected_fields_dropped", {"actor": actor, "fields": viol})
        conflicts.append(jcv)
        cl_append(cl, actor=actor, op="conflict", entity="project", base_revision=lrv,
                  rationale="ownership violation dropped: " + ",".join(viol),
                  conflict=state["joint_conflicts"][-1]["j_id"])
    applied, diverg = [], []
    for f in changed:
        if f not in own:
            continue
        val = incoming.get("_changes", {}).get(f)
        led = state["_field_ledger"].get(f)
        if led and led["rev"] == lrv and led["actor"] != actor and led["value_sha"] != canon_sha(val):
            branch_seq[0] += 1
            bid = f"BR-{branch_seq[0]:02d}"
            state["conflict_branches"].append({"branch_id": bid, "base_rev": lrv, "field": f,
                                               "actor": actor, "value_sha": canon_sha(val),
                                               "payload": val})
            jc = _new_conflict(state, "divergent", "held",
                               {"field": f, "branch": bid, "other_actor": led["actor"]})
            cl_append(cl, actor="adapter", op="diverge", entity=f"project", field=f,
                      base_revision=lrv, rationale=f"same-base divergence held branch={bid}",
                      conflict=jc["j_id"])
            diverg.append(jc)
            continue
        _accept_field(state, f, val, actor, lrv)
        applied.append(f)
    if applied:
        state["revision"]["project_rev"] = lrv + 1
        ps = next((x for x in state["revision"]["per_skill"] if x["skill"] == actor), None)
        if ps:
            ps["rev"] = lrv + 1
            ps["payload_sha256"] = scope_hash(state, actor)
        cl_append(cl, actor=actor, op="update", entity="project", base_revision=lrv,
                  rationale="merged fields: " + ",".join(applied))
    return state, (conflicts + diverg)


def merge_round(state, payloads, seq=[0]):
    """同一 base_revision 的批量到达：无碰撞字段合并，碰撞字段双保存 held，不按时序自动取胜。payloads=[(actor, incoming)]"""
    base = state["revision"]["project_rev"]
    byfield = {}
    out_conf = []
    for actor, inc in payloads:
        if inc.get("project_id") != state["project_id"]:
            out_conf.append(_new_conflict(state, "identity", "rejected", {"actor": actor})); continue
        if inc.get("revision", {}).get("project_rev", base) != base:
            k = "stale_base" if inc["revision"].get("project_rev", 0) < base else "out_of_date_local"
            out_conf.append(_new_conflict(state, k, "rejected" if k == "stale_base" else "held",
                                          {"actor": actor})); continue
        own = OWNERSHIP.get(actor, set())
        for f in inc.get("_changed_fields", []):
            if f not in own:
                out_conf.append(_new_conflict(state, "ownership", "rejected_fields_dropped",
                                              {"actor": actor, "field": f})); continue
            byfield.setdefault(f, []).append((actor, inc["_changes"][f]))
    merged = {}
    for f, lst in byfield.items():
        if len({canon_sha(v) for _, v in lst}) > 1:
            bids = []
            for a, v in lst:
                seq[0] += 1
                bid = f"BR-{seq[0]:02d}"
                bids.append(bid)
                state["conflict_branches"].append({"branch_id": bid, "base_rev": base, "field": f,
                                                   "actor": a, "value_sha": canon_sha(v), "payload": v})
            jc = _new_conflict(state, "divergent", "held", {"field": f, "branches": bids})
            out_conf.append(jc)
            cl_append(state["changelog"], actor="adapter", op="diverge", entity=f"project", field=f,
                      base_revision=base, rationale=f"divergent held: {','.join(bids)}",
                      conflict=jc["j_id"])
        else:
            merged[f] = (lst[0][0], lst[0][1])
    if merged:
        st, _ = None, None
        for f, (a, v) in merged.items():
            _accept_field(state, f, v, a, base)
        state["revision"]["project_rev"] = base + 1
        cl_append(state["changelog"], actor=",".join(sorted({a for a, _ in merged.values()})),
                  op="update", entity="project", base_revision=base,
                  rationale="merge_round applied: " + ",".join(merged))
    return state, out_conf


def _accept_field(state, f, val, actor, rev):
    if f == "official_nodes":
        for n in val:
            if n.get("official") == "confirmed" and not n.get("evidence_refs"):
                n["official"] = "unknown"
                cl_append(state["changelog"], actor="adapter", op="promote_reject",
                          entity=f"node:{n['node_id']}", base_revision=rev + 1,
                          rationale="R3 confirmed 无证据 → unknown")
        state["official_nodes"] = val
    elif f in ("sources", "evidence", "competition"):
        state[f] = val
    elif f == "projections":
        state["projections"] = val
    elif f == "tasks_schedule":
        for ts in val:
            tgt = next((x for x in state["tasks"] if x["task_id"] == ts["task_id"]), None)
            if tgt:
                tgt["schedule"] = ts["schedule"]
    _touch_ledger(state, f, actor, val, state["revision"]["project_rev"])


def _new_conflict(state, kind, result, details):
    j = {"j_id": f"J-{len(state['joint_conflicts'])+1:02d}", "kind": kind,
         "state": result, "details": details}
    state["joint_conflicts"].append(j)
    return j


def adjudicate(state, branch_id, actor="user"):
    b = next((x for x in state["conflict_branches"] if x["branch_id"] == branch_id), None)
    if not b:
        return state, "branch not found"
    def _hit(x):
        d = x.get("details", {})
        return d.get("branch") == branch_id or branch_id in (d.get("branches") or [])
    jc = next((x for x in state["joint_conflicts"] if _hit(x)), None)
    lrv = state["revision"]["project_rev"]
    state["_field_ledger"].pop(b["field"], None)  # 裁决在当前 head 重新落地
    _accept_field(state, b["field"], b["payload"], b["actor"], lrv)
    state["revision"]["project_rev"] = lrv + 1
    if jc:
        jc["state"] = "adjudicated"
    cl_append(state["changelog"], actor=actor, op="adjudicate", entity=f"conflict:{branch_id}",
              base_revision=lrv, rationale=f"selected branch {branch_id} field={b['field']}")
    return state, "ok"


# ---------------- planner 快照 v101 ----------------
def planner_snippet(env, tm_risks=None):
    lines = [f"## §8 排期快照（ZST-JS/1.0.1；数据源 Task Manager 0.4.2.4 脚本计算 rev={env['revision']['project_rev']}；"
             f"基线完工 {env['projections'].get('base_finish') or '无法确定'} / 动态完工 {env['projections'].get('dynamic_finish') or '无法确定'}；"
             f"可信度 {env['projections']['level']}）",
             "| 任务 | confidence | 系统状态 | 基线ES | 基线EF | 动态预测完成(来源) | 预计完成(实测依据) | 实测完成 |",
             "|---|---|---|---|---|---|---|---|"]
    for t in env["tasks"]:
        s = t.get("schedule") or {}
        conf = s.get("confidence", "unreliable")
        mark = " ⚠候选值待确认" if conf == "provisional" else (" †不可信" if conf == "unreliable" else "")
        if not s.get("computed"):
            why = (s.get("reason") or "占位日期非有效CPM结果")[:18]
            cells = ["—(不可算:" + why + ")"] * 4 + ["待确认(缺实测依据)", "待补实际日期"]
        else:
            v2 = s.get("projected_ef_v2") or "待确认"
            v2src = (s.get("projection_v2_source") or "")[:16]
            cells = [s.get("es", "—"), s.get("ef", "—"), f"{v2}({v2src})",
                     s.get("projected_finish") or "待补完成依据",
                     (t.get("user", {}).get("actual_finish") or "未记录")]
        lines.append("| " + " | ".join([t["task_id"], conf + mark, s.get("status_system", "—")] + cells) + " |")
    unp = sum(1 for t in env["tasks"] if not (t.get("schedule") or {}).get("computed"))
    prov = sum(1 for t in env["tasks"] if (t.get("schedule") or {}).get("confidence") == "provisional")
    lines.append("")
    lines.append(f"> 口径：computed=false {unp} 项占位日期已掩码；provisional {prov} 项为候选值待用户确认；实测完成需用户补录。")
    if tm_risks is not None:
        lines += ["", "## §9 风险（同快照 rev）",
                  "| 任务 | raw_task_id | 官方 | 截止(原文) | 预计超期(天) | 依据 | 受影响下游 |",
                  "|---|---|---|---|---|---|---|"]
        rawmap = {t["task_id"]: t.get("raw_task_id", t["task_id"]) for t in env["tasks"]}
        nodes = {n["label"].split(" ")[0]: n for n in env.get("official_nodes", [])}
        for r in tm_risks:
            nd = nodes.get(r["task"])
            lab = "已确证(confirmed)" if nd and nd.get("official") == "confirmed" else "未知（保护）"
            lines.append(f"| {r['task']} | {rawmap.get(r['task'], '—')} | {lab} | {r.get('due_raw') or r['due']} | "
                         f"{r['delay_days']} | {r.get('risk_basis', 'baseline_schedule')} | "
                         f"{';'.join(a['task'] for a in r['affected_downstream'])} |")
    return "\n".join(lines)
