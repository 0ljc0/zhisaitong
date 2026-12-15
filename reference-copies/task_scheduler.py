#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""campus-task-manager v0.4.2.3 — deterministic scheduler (export display fixes: BUG-12/13).

Modes: analyze | check | update | export. All date/time math here; no LLM estimation.
Never writes to any input path; export re-loads and verifies the produced workbook.
"""
import argparse, json, re, sys
from datetime import datetime, date, timedelta, time
from pathlib import Path

EOD = time(23, 59, 59)
DAY = timedelta(days=1)
EMPTY_DEP_TOKENS = {"无", "—", "－", "-", "–", "/", "\\", "不适用", "n/a", "na", "none", "暂无", "无前置", "无依赖"}

COL_ALIASES = {
    "id":       ["任务编号", "编号", "任务id", "id", "序号", "no", "任務編號"],
    "name":     ["任务名称", "任务", "工作项", "名称", "task", "任務名稱"],
    "deps":     ["前置任务", "依赖", "前置", "depends on", "dependency", "predecessors", "前驅任务"],
    "start":    ["开始日期", "开始时间", "开始", "起始日期", "计划开始", "start"],
    "due":      ["截止日期", "结束日期", "截止", "完成时间", "截止时间", "due", "deadline", "计划完成"],
    "dur":      ["工期", "工期(天)", "工期（天）", "天数", "duration"],
    "owner":    ["负责人", "责任人", "执行人", "owner", "assignee"],
    "prog":     ["进度", "完成度", "完成进度", "实际进度", "progress", "进度(%)", "进度（%）"],
    "planned":  ["计划进度", "计划完成度", "planned progress"],
    "status":   ["状态", "任务状态", "status", "阶段"],
    "official": ["官方截止", "硬性截止", "是否官方截止", "hard deadline", "official"],
    "notes":    ["备注", "说明", "证据来源", "依据", "notes", "evidence"],
    "ofev":     ["官方证据", "官方依据", "official evidence", "official_evidence"],
    "astart":   ["实际开始", "实际开始日期", "实际开工", "实际开工日期", "actual start", "actual_start"],
    "afinish":  ["实际完成", "实际完成日期", "完成日期", "实际完工", "actual finish", "actual_finish"],
    "remaining":["剩余工期", "剩余工期(天)", "剩余工期（天）", "剩余天数", "确认剩余工期", "remaining", "remaining_days"],
}
OFFICIAL_TRUTHY = {"是", "y", "yes", "true", "官方", "硬", "硬性", "1"}


def norm_header(h):
    if h is None:
        return None
    s = str(h).strip().lower().replace(" ", "").replace("（", "(").replace("）", ")")
    for key, aliases in COL_ALIASES.items():
        if s in [a.lower().replace(" ", "") for a in aliases]:
            return key
    return None


def _fmt_has_time(fmt):
    return bool(re.search(r"[hH]", fmt or ""))


def parse_value_dt(value, end_of_day=True, number_format=None):
    """-> (dt|None, precision, note); precision in {date, time, None}
    Excel 日期单元格(午夜且格式无时分) 视为 date；显式 00:00(格式含 h) 视为 time。BUG-12"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, None, "empty"
    if isinstance(value, datetime):
        if value.time() != time(0, 0):
            return value, "time", ""
        if _fmt_has_time(number_format):
            return value, "time", "explicit_midnight_by_fmt"
        base = value if not end_of_day else value.replace(hour=23, minute=59, second=59)
        return base, "date", "midnight→EOD(截止)" if end_of_day else "date_only"
    if isinstance(value, date):
        base = datetime.combine(value, EOD if end_of_day else time(0, 0))
        return base, "date", "date_only"
    txt = str(value).strip()
    m = re.match(r"^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})[日]?[ T]*(\d{1,2})?[:：]?(\d{2})?[:：]?(\d{2})?$", txt)
    if not m:
        return None, None, f"unparsed:{txt}"
    y, mo, d, hh, mm, ss = m.groups()
    if hh == "24" and (not mm or mm == "00"):
        nxt = datetime(int(y), int(mo), int(d)) + DAY
        return nxt, "time", "24:00→次日00:00"
    if hh is not None:
        try:
            v0 = datetime(int(y), int(mo), int(d), int(hh), int(mm or 0), int(ss or 0))
            if hh == "00" and (mm in (None, "00")) and ss == "00" and end_of_day:
                return v0.replace(hour=23, minute=59, second=59), "date", "serialized_midnight→date(EOD)"
            return v0, "time", ""
        except ValueError:
            return None, None, f"invalid_time:{txt}"
    base = datetime(int(y), int(mo), int(d), EOD.hour, EOD.minute, EOD.second) if end_of_day \
        else datetime(int(y), int(mo), int(d))
    return base, "date", "date_only→EOD" if end_of_day else "date_only"


def _num_dur(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, "empty"
    if isinstance(value, (int, float)):
        v = float(value)
    else:
        m = re.fullmatch(r"\s*([+-]?\d+(?:\.\d+)?)\s*(?:天|d|D)?\s*", str(value))
        if not m:
            return None, "bad"
        v = float(m.group(1))
    if v < 0:
        return None, "negative"
    return v, "ok"


def parse_dur(value):
    """工期口径：负数/0/非法一律拒绝。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, None
    if isinstance(value, (int, float)):
        v = float(value)
    else:
        m = re.fullmatch(r"\s*([+-]?\d+(?:\.\d+)?)\s*(?:天|d|D)?\s*", str(value))
        if not m:
            return None, f"invalid_duration_format:{value}"
        v = float(m.group(1))
    v, kind = _num_dur(value)
    if kind == "negative":
        return None, f"invalid_duration_negative:{value}"
    if kind == "ok" and v == 0:
        return None, "invalid_duration_zero"
    return (v, None) if kind == "ok" else (None, f"invalid_duration_format:{value}")


def parse_remaining(value):
    """剩余工期口径（BUG-06）：0 合法；空=None；负数/非法拒绝。"""
    v, kind = _num_dur(value)
    if kind == "negative":
        return None, f"invalid_remaining_negative:{value}"
    if kind == "bad":
        return None, f"invalid_remaining_format:{value}"
    if kind == "empty":
        return None, None
    return v, None


def parse_prog(value, src="user"):
    """-> (float|None, err|None). BUG-17: 越界报错不夹紧。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, None
    v = None
    if isinstance(value, (int, float)):
        v = float(value) * 100 if 0 <= value <= 1 else float(value)
    else:
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*%?\s*", str(value))
        if not m:
            return None, f"invalid_progress({src}):{value}"
        v = float(m.group(1))
    if v < 0 or v > 100:
        return None, f"progress_out_of_range({src}):{v}"
    return v, None


def parse_deps(value):
    """统一结构 [{from,type(=FS默认),lag,inferred,unparsed}]；无/—/不适用=空依赖。BUG-02/BUG-15"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return []
    toks, buf, depth = [], "", 0
    for ch in str(value):
        if ch in "（(":
            depth += 1; buf += ch
        elif ch in "）)":
            depth = max(0, depth - 1); buf += ch
        elif depth == 0 and ch in ";；,，、\n":
            toks.append(buf); buf = ""
        else:
            buf += ch
    toks.append(buf)
    items = []
    for tok in toks:
        tok = tok.strip()
        if not tok or tok.lower() in EMPTY_DEP_TOKENS:
            continue
        m = re.match(r"^([A-Za-z0-9_\-]+)\s*(?:[（(]\s*(SS|FS|FF|SF)?\s*(?:[,，]?\s*([+-]?\d+(?:\.\d+)?)\s*(小时|h|H|天|d|D|周|w|W|月|分钟|min|M)?\s*)?[)）])?\s*$", tok)
        if not m:
            items.append({"from": tok, "type": "FS", "lag": 0.0, "inferred": True, "unparsed": True})
            continue
        tid, typ, lag, unit = m.group(1), m.group(2), m.group(3), m.group(4)
        lagv = 0.0
        if lag:
            lnum = float(lag)
            if unit in ("小时", "h", "H"):
                lagv = lnum / 24.0
            elif unit in (None, "天", "d", "D"):
                lagv = lnum
            else:
                items.append({"from": tok, "type": typ or "FS", "lag": 0.0, "inferred": True,
                              "unparsed": True, "unit_rejected": unit})
                continue
        items.append({"from": tid, "type": typ or "FS", "lag": lagv,
                      "inferred": typ is None, "unparsed": False})
    return items


def _set_due(t, val, source="user_edit"):
    """item-1: due/due_bound/due_raw/due_precision 四字段同步更新，旧值快照留痕。"""
    v, prec, note = parse_value_dt(val, end_of_day=True)
    if v is None:
        return None
    snap_old = {k: t.get(k) for k in ("due", "due_raw", "due_precision", "due_bound")}
    t["due_raw"] = str(val); t["due_precision"] = prec
    dnorm = v.replace(hour=23, minute=59, second=59) if prec == "date" else v
    t["due"] = _iso(dnorm)
    t["due_bound"] = _iso(dnorm + timedelta(seconds=1)) if prec == "date" else _iso(v)
    if snap_old.get("due"):
        t.setdefault("due_history", []).append({"ts": datetime.now().isoformat(timespec="seconds"),
                                                "old": snap_old, "source": source})
    return note


def _iso(dt):
    return dt.isoformat(sep=" ", timespec="seconds") if dt else None


def _dt(s):
    return datetime.fromisoformat(s) if s else None


def days(a, b):
    """带小时精度差值(天, 2 位小数)。BUG-06"""
    if a is None or b is None:
        return None
    return round((b - a).total_seconds() / 86400.0, 2)


def candidate_duration(start, due, p_start, p_due):
    """BUG-04: 缺工期时按完整计划窗口给出候选值(推导标记,待确认)。"""
    if start is None or due is None:
        return None
    if p_start == "date" and p_due == "date":
        c = (due.date() - start.date()).days + 1
    else:
        c = days(start, due)
    return round(c, 2) if c and c > 0 else None


def normalize_task(fields, row_num=None):
    """fields: {col: (value, number_format)}"""
    issues = []
    sv, sf = _vf(fields.get("start")); dv, df = _vf(fields.get("due"))
    start, p_start, sn = parse_value_dt(sv, end_of_day=False, number_format=sf)
    due, p_due, dn = parse_value_dt(dv, end_of_day=True, number_format=df)
    if sn and sn.startswith(("unparsed", "invalid")):
        issues.append(f"start_{sn}")
    if dn and dn.startswith(("unparsed", "invalid")):
        issues.append(f"due_{dn}")
    elif dn and dn.startswith("24:00"):
        issues.append(f"due_24:00→次日00:00(原文保留 {dn})")
    dur, derr = parse_dur(fields.get("dur", (None,))[0])
    if derr:
        issues.append(derr + "→拒绝(非法值不用候选工期补位)")
    dur_src = "user"
    if dur is None and derr is None and start and due:  # 仅"缺失"才给候选；负数/0/格式错保持拒绝
        dur = candidate_duration(start, due, p_start, p_due)
        dur_src = "derived_from_planned_window_pending"
        if dur:
            issues.append("missing_duration→候选工期待确认")
    if dur is None and not derr:
        issues.append("missing_duration→待确认")
    if start is None:
        issues.append("missing_start→确认(并行/锚点推断)")
    if due is None:
        issues.append("missing_due→待确认")
    if due and p_due == "date":
        due = due.replace(hour=23, minute=59, second=59)
    due_bound = _iso(due + timedelta(seconds=1)) if (due and p_due == "date") else _iso(due)
    prog, perr = parse_prog(fields.get("prog", (None,))[0])
    if perr:
        issues.append(perr); prog = None
    plg, plerr = parse_prog(fields.get("planned", (None,))[0], "planned")
    if plerr:
        issues.append(plerr); plg = None
    deps = parse_deps(fields.get("deps", (None,))[0])
    for d in deps:
        if d["inferred"]:
            issues.append(f"dep_type_inferred:{d['from']}")
        if d.get("unparsed"):
            issues.append(f"dep_unparsed:{d['from']}")
        if d["type"] == "SF":
            issues.append(f"dep_unsupported_SF:{d['from']}")
    av, afm = _vf(fields.get("astart")); fv, ffm = _vf(fields.get("afinish"))
    astart, _, _ = parse_value_dt(av, end_of_day=False, number_format=afm)
    afinish, _, _ = parse_value_dt(fv, end_of_day=True, number_format=ffm)
    rem, rerr = parse_remaining(fields.get("remaining", (None,))[0])
    if rerr:
        issues.append(rerr + "→剩余工期待确认")
        rem = None
    for d in deps:
        if d.get("unit_rejected"):
            issues.append(f"dep_unit_unsupported:{d['from']}(单位{d['unit_rejected']})→该边未参与计算")
    off = fields.get("official", (None,))[0]
    ofev = str(_vf(fields.get("ofev", (None,)))[0] or "").strip() or None
    due_official = norm_official(off) if off not in (None, "") else None
    if due_official is not True and str(off).strip().lower() in OFFICIAL_TRUTHY:
        issues.append("official_unrecognized_value→unknown(保护)")
    if due_official is True and not ofev:
        issues.append("official_flag_without_evidence→unknown(普通备注/证据来源列不得作为官方证据)")
        due_official = None
    status = str(fields.get("status", ("",))[0] or "").strip() or None
    if due and due_official is None:
        issues.append("official_status_unknown(无标注来源，按保护处理)")
    return {"id": str(fields.get("id", ("?",))[0]).strip(),
            "name": str(fields.get("name", ("", ))[0] or "").strip(),
            "deps": deps,
            "start": _iso(start), "start_raw": str(fields.get("start", ("",))[0] or ""), "start_precision": p_start,
            "actual_start": _iso(astart), "actual_finish": _iso(afinish), "remaining_days_user": rem,
            "due": _iso(due), "due_raw": str(fields.get("due", ("",))[0] or ""), "due_precision": p_due,
            "due_bound": due_bound, "due_is_official": due_official, "official_evidence": ofev,
            "duration_days": dur, "duration_source": dur_src,
            "owner": str(fields.get("owner", ("",))[0] or "").strip(),
            "progress_user": prog, "progress_planned": plg, "status_user": status,
            "issues": issues, "row": row_num, "source": "xlsx",
            "notes": str(fields.get("notes", ("",))[0] or "")}


def _vf(pair):
    if pair is None:
        return (None, None)
    if isinstance(pair, tuple):
        return (pair[0], pair[1] if len(pair) > 1 else None)
    return (pair, None)


def find_header(ws, max_scan=6):
    rows = list(ws.iter_rows(max_row=max_scan))
    for idx, row in enumerate(rows):
        mapped = [norm_header(c.value) for c in row]
        if "id" in mapped and "name" in mapped:
            return idx, mapped, row
    return None, None, None


def pick_sheet(wb, want=None):
    """BUG-01: 优先"任务与倒排"，其次含"任务"，按 (优先级, 数据行数) 评分；不默认第一张。"""
    info = []
    for ws in wb.worksheets:
        hidx, mapped, _ = find_header(ws)
        usable = hidx is not None
        name = ws.title or ""
        pri = 100 if "任务与倒排" in name else (60 if "任务" in name else 0) if usable else 0
        info.append({"sheet": name, "usable": usable, "header_row": (hidx + 1) if usable else None,
                     "headers": [str(r.value) for r in ws[1][:12]] if ws.max_row >= 1 else [],
                     "score": pri + (ws.max_row or 0)})
    if want:
        if want not in wb.sheetnames:
            raise ValueError(f"指定工作表不存在: {want}；现有: {wb.sheetnames}")
        return wb[want], info
    usable = [i for i in info if i["usable"]]
    if not usable:
        raise ValueError(f"未找到含任务编号+任务名称的工作表；各表首行={[(i['sheet'], i['headers'][:8]) for i in info]}")
    best = max(usable, key=lambda x: x["score"])
    return wb[best["sheet"]], info


def load_xlsx(path, sheet=None):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws, infos = pick_sheet(wb, sheet)
    hidx, mapped, _ = find_header(ws)
    tasks, warnings = [], []
    for r_no, row in enumerate(ws.iter_rows(min_row=hidx + 2), start=hidx + 2):
        fields = {}
        for c, key in zip(row, mapped):
            if key:
                fields[key] = (c.value, c.number_format)
        if not fields or fields.get("id", (None,))[0] in (None, ""):
            if any(c.value not in (None, "") for c in row):
                warnings.append(f"行{r_no}: 缺任务编号，跳过")
            continue
        tasks.append(normalize_task(fields, row_num=r_no))
    return {"sheet": ws.title, "sheets_survey": infos,
            "header_row": hidx + 1,
            "headers_raw": [str(c.value) if c.value else "" for c in ws.iter_rows(min_row=hidx + 1, max_row=hidx + 1).__next__()],
            "tasks": tasks, "row_warnings": warnings}


# ---------------- part B: graph & CPM (BUG-03/05/06/07/08/09/10/11) ----------------

CONF = ["exact", "provisional", "unreliable"]


def conf_max(a, b):
    return a if CONF.index(a) >= CONF.index(b) else b


def successors_map(tasks):
    by_id = {t["id"]: t for t in tasks}
    succ = {t["id"]: [] for t in tasks}
    for t in tasks:
        for d in t["deps"]:
            if d["from"] in succ:
                succ[d["from"]].append((t["id"], d))
    return by_id, succ


def tarjan_cycles(by_id, succ):
    """真环成员 = 可经由后继路径回到自身的节点（含自环）。小图 O(V*(V+E)) 可靠实现。"""
    cyc = set()
    for n in by_id:
        seen, q = set(), [m for m, _d in succ.get(n, [])]
        while q:
            m = q.pop()
            if m == n:
                cyc.add(n); break
            if m in seen:
                continue
            seen.add(m)
            q.extend(s for s, _d in succ.get(m, []))
    return sorted(cyc)


def analyze_graph(tasks):
    errors, warnings = [], []
    first = {}
    active = []
    for t in tasks:
        if t["id"] in first:
            errors.append({"kind": "duplicate_id", "id": t["id"], "rows": [first[t["id"]], t.get("row")],
                           "action": "重复编号已从计算中剔除(保留首行)，请改号后复算"})
        else:
            first[t["id"]] = t.get("row")
            active.append(t)
    by_id, succ = successors_map(active)
    for t in active:
        for d in t["deps"]:
            if d["from"] == t["id"]:
                errors.append({"kind": "self_dependency", "task": t["id"]})
            elif d["from"] not in by_id:
                errors.append({"kind": "unknown_dependency", "task": t["id"], "ref": d["from"]})
            if d["type"] == "SF":
                warnings.append({"kind": "unsupported_dep_type_SF", "task": t["id"], "dep": d["from"],
                                 "action": "SF 不参与计算，该任务不可信(exact 被剥夺)"})
    cycle = set(tarjan_cycles(by_id, succ))
    blocked = set()
    q = list(cycle)
    while q:
        n = q.pop()
        for m, _d in succ.get(n, []):
            if m not in blocked and m not in cycle:
                blocked.add(m); q.append(m)
    indeg = {tid: 0 for tid in by_id if tid not in cycle}
    adj = {tid: [] for tid in by_id if tid not in cycle}
    for tid in indeg:
        for d in by_id[tid]["deps"]:
            if d["from"] in indeg:
                adj[d["from"]].append(tid); indeg[tid] += 1
    order, dq = [], sorted(k for k, v in indeg.items() if v == 0)
    while dq:
        n = dq.pop(0); order.append(n)
        for m in sorted(adj[n]):
            indeg[m] -= 1
            if indeg[m] == 0:
                dq.append(m)
    return {"tasks": active, "by_id": by_id, "succ": succ, "errors": errors, "warnings": warnings,
            "cycle": sorted(cycle), "cycle_blocked": sorted(blocked), "order": order}


def time_conflicts(by_id, order):
    """BUG-03: 全程 None-safe；支持带符号 lag 的计划比对。"""
    out = []
    for tid in order:
        t = by_id[tid]
        ts, td = _dt(t["start"]), _dt(t["due"])
        for d in t["deps"]:
            p = by_id.get(d["from"])
            if not p or d["type"] == "SF":
                continue
            ps, pd = _dt(p["start"]), _dt(p["due"])
            lag = timedelta(days=d.get("lag") or 0)
            if d["type"] == "FS" and pd and ts and pd + lag > ts:
                out.append({"task": tid, "pred": p["id"], "type": "FS", "lag": d.get("lag", 0),
                           "kind": "pred_finish_after_start", "severity": "high",
                           "detail": f"{p['id']}计划结束(含lag) {pd + lag:%m-%d %H:%M} > {tid}计划开始 {ts:%m-%d %H:%M}"})
            elif d["type"] == "SS" and ps and ts and ps + lag > ts:
                out.append({"task": tid, "pred": p["id"], "type": "SS", "lag": d.get("lag", 0),
                           "kind": "ss_pred_start_after", "severity": "mid", "detail": "SS 前置开始(含lag)晚于后继计划开始"})
            elif d["type"] == "FF" and pd and td and pd + lag > td:
                out.append({"task": tid, "pred": p["id"], "type": "FF", "lag": d.get("lag", 0),
                           "kind": "ff_pred_due_after", "severity": "mid", "detail": "FF 前置截止(含lag)晚于后继截止"})
    return out


def _bound(t):
    return _dt(t.get("due_bound") or t.get("due"))


def cpm(project, today):
    G = analyze_graph(project["tasks"])
    by_id, succ, order = G["by_id"], G["succ"], G["order"]
    now0 = datetime.combine(today, time(0, 0))
    starts = [_dt(t["start"]) for t in G["tasks"] if t.get("start")]
    anchor = _dt(project.get("anchor_date")) if project.get("anchor_date") else (min(starts) if starts else now0)
    es, ef, computed, conf, reason = {}, {}, {}, {}, {}
    # ---- phase A: forward (BUG-11 先算时间) ----
    for tid in order:
        t = by_id[tid]
        dur = t.get("duration_days")
        cand = [anchor]
        if _dt(t["start"]):
            cand.append(_dt(t["start"]))
        ok_conf = "provisional" if any(d["inferred"] or d.get("unparsed") for d in t["deps"]) else "exact"
        if t.get("duration_source") == "derived_from_planned_window_pending":
            ok_conf = "provisional"
        pred_uncertain = None
        for d in t["deps"]:
            p = d["from"]
            if p not in es:  # 幽灵引用/环上/被环阻塞：占位日期一律不采信为约束
                ok_conf = "unreliable"
                if p in by_id and not d.get("unparsed"):
                    pred_uncertain = pred_uncertain or p
                continue
            if not computed.get(p):  # item-3 下游污染拦截
                ok_conf = "unreliable"
                pred_uncertain = pred_uncertain or p
                continue
            lag = timedelta(days=d.get("lag") or 0)
            if d["type"] == "FS" and ef.get(p):
                cand.append(ef[p] + lag)
            elif d["type"] == "SS":
                cand.append(es[p] + lag)
            elif d["type"] == "FF" and ef.get(p) and dur is not None:
                cand.append(ef[p] + lag - timedelta(days=dur))
            elif d["type"] == "SF":
                ok_conf = "unreliable"; continue
            ok_conf = conf_max(ok_conf, conf[p])
        e0 = max(cand)
        es[tid] = e0
        conf[tid] = ok_conf
        if pred_uncertain:
            ef[tid] = _dt(t["due"]) or (e0 + timedelta(days=1))
            computed[tid] = False
            reason[tid] = f"pred_not_computed(前置{pred_uncertain}不可算，占位日期不采信)"
            continue
        if dur is None:
            ef[tid] = _dt(t["due"]) or (e0 + timedelta(days=1))
            computed[tid] = False; reason[tid] = "insufficient_data(缺工期且无法推导)"
        else:
            ef[tid] = e0 + timedelta(days=dur)
            computed[tid] = True
    for tid in G["cycle"]:
        t = by_id[tid]
        ps, pd = _dt(t["start"]), _dt(t["due"])
        es[tid] = ps or anchor; ef[tid] = pd or (es[tid] + timedelta(days=t.get("duration_days") or 1))
        computed[tid] = False; conf[tid] = "unreliable"; reason[tid] = "cycle_member(循环依赖)"
    for tid in G["cycle_blocked"]:
        t = by_id[tid]
        ps, pd = _dt(t["start"]), _dt(t["due"])
        es[tid] = ps or anchor; ef[tid] = pd or (es[tid] + timedelta(days=t.get("duration_days") or 1))
        computed[tid] = False; conf[tid] = "unreliable"; reason[tid] = "blocked_by_cycle(被循环依赖阻塞)"
    computed_ef = [ef[k] for k in ef if computed.get(k)]
    proj_finish = max(computed_ef) if computed_ef else anchor
    # (动态预测层见状态阶段之后)
    # ---- phase B: backward (BUG-05 负浮动保真；BUG-07 lag 正负) ----
    ls, lf = {}, {}
    for tid in reversed(order + G["cycle"] + G["cycle_blocked"]):
        t = by_id[tid]
        pd = _bound(t)
        cur = pd if pd else proj_finish
        for stid, dep in succ.get(tid, []):
            if stid not in ls or dep["type"] == "SF":
                continue
            lag = timedelta(days=dep.get("lag") or 0)
            dur_t = t.get("duration_days")
            if dep["type"] == "FS":
                cur = min(cur, ls[stid] - lag)
            elif dep["type"] == "SS" and dur_t is not None:
                # LS_A ≤ LS_B − L ⇒ LF_A ≤ LS_B − L + dur_A（v0.4.2：lag 取负号方向修正）
                cur = min(cur, ls[stid] - lag + timedelta(days=dur_t))
            elif dep["type"] == "FF":
                cur = min(cur, lf[stid] - lag)
        lf[tid] = cur
        dur = t.get("duration_days")
        ls[tid] = cur - timedelta(days=dur) if dur is not None else es[tid]
        if not computed.get(tid):
            reason.setdefault(tid, reason.get(tid, "uncomputed_in_chain"))
    # ---- phase C: 状态判定（读取完整排期后可信） ----
    sched = {}
    done = {tid: (by_id[tid].get("status_user") == "已完成" or (by_id[tid].get("progress_user") or 0) >= 100
                  or bool(by_id[tid].get("actual_finish"))) for tid in by_id}
    for tid in by_id:
        t = by_id[tid]
        pd, pb = _dt(t["due"]), _bound(t)
        slack = days(es[tid], ls[tid])
        buf = days(ef[tid], pb) if pb and ef[tid] else None
        pred_states = [done.get(d["from"], False) for d in t["deps"]]
        if done[tid]:
            st = "已完成"
        elif not computed[tid]:
            st = "数据不足" if "insufficient" in reason.get(tid, "") else ("循环依赖" if "cycle_member" in reason.get(tid, "") else "被循环阻塞")
        elif pd and now0 > pd:
            st = "已逾期"
        elif t["deps"] and not all(pred_states) and now0 >= (_dt(t["start"]) or es[tid]):
            st = "受阻(前置未完)"
        elif (t.get("progress_user") or 0) > 0:
            st = "进行中"
        elif now0 >= es[tid]:
            st = "应已启动"
        else:
            st = "未开始"
        ptime = None
        if t.get("progress_user") is None and computed[tid] and ef[tid] > es[tid]:
            ptime = round(min(max((now0 - es[tid]).total_seconds() / (ef[tid] - es[tid]).total_seconds(), 0), 1) * 100, 1)
        ast_, afi_ = _dt(t.get("actual_start")), _dt(t.get("actual_finish"))
        remu = t.get("remaining_days_user")
        pu = t.get("progress_user")
        proj_dt, proj_src = None, None
        if done[tid]:
            if afi_ is not None:
                proj_dt, proj_src = afi_, "actual_finish(实际完成日期)"
            else:
                proj_dt, proj_src = None, "completed_without_date→实际完成日期待补充(不以计划EF冒充)"
        elif remu is not None and remu >= 0:
            proj_dt, proj_src = now0 + timedelta(days=remu), "user_remaining(用户确认剩余工期)"
        elif ast_ and pu is not None and 0 < pu < 100 and now0 > ast_:
            elapsed = (now0 - ast_).total_seconds() / 86400.0
            est_total = elapsed / (pu / 100.0)
            proj_dt = ast_ + timedelta(days=round(est_total * 1440) / 1440)
            proj_src = "pace_derived(实际开始+实际进度外推，需用户确认)"
        else:
            proj_src = "insufficient→待确认(无实测依据，不以计划流逝推断完成)"
        odays = days(pb, now0) if (pb and now0 > pb and not done[tid]) else 0.0
        sched[tid] = {
            "es": es[tid].isoformat(sep=" ", timespec="minutes"),
            "ef": ef[tid].isoformat(sep=" ", timespec="minutes"),
            "ls": ls[tid].isoformat(sep=" ", timespec="minutes") if tid in ls else None,
            "lf": lf[tid].isoformat(sep=" ", timespec="minutes") if tid in lf else None,
            "slack_days": slack if computed[tid] else None,
            "buffer_to_due_days": buf if computed[tid] else None,
            "critical": bool(computed[tid] and slack is not None and slack <= 0),
            "computed": computed[tid], "confidence": conf[tid],
            "reason": reason.get(tid),
            "status_system": st,
            "progress_time_pct": ptime,
            "remaining_days": max(days(now0, ef[tid]) if ef[tid] and not done[tid] else 0.0, 0.0),
            "projected_finish": (proj_dt.isoformat(sep=" ", timespec="minutes") if proj_dt else None),
            "projection_source": proj_src,
            "overdue_days_measured": odays,
        }
    # ---- 动态预测层（状态表完成后执行；基线 ES/EF/LS/LF 不受影响）----
    pef, psrc = {}, {}
    unconf_done, pend_down = set(), set()
    for tid in order + G["cycle"] + G["cycle_blocked"]:
        t = by_id[tid]; own = sched[tid]
        cands, pred_gap, propagates, pending_up = [], False, False, False
        for d in t["deps"]:
            pp = d["from"]
            if pp not in sched:
                continue
            lag = timedelta(days=d.get("lag") or 0)
            if d["type"] == "SF":
                pred_gap = True; continue
            p_done_nodate = (sched[pp].get("projection_source") or "").startswith("completed_without_date")
            if p_done_nodate:
                pred_gap = True; pending_up = True   # BUG-11：不吃已报完成无日期任务的基线EF
                continue
            own_d = t.get("duration_days")
            if d["type"] == "FF":
                adj = timedelta(0)                    # BUG-10：FF=完成时间约束，不减自身工期
            else:
                adj = timedelta(days=own_d) if own_d else timedelta(0)  # FS 精确；SS 为保守近似
            if pef.get(pp) is not None:
                cands.append(pef[pp] + lag + adj); propagates = True
            elif sched[pp]["computed"]:
                cands.append(ef[pp] + lag + adj)
            else:
                pred_gap = True
        if not own["computed"] and not own["projected_finish"]:
            pef[tid] = None; psrc[tid] = "insufficient→待确认(自身不可计算)" + ("(含不可算上游)" if pred_gap else ""); continue
        if (own["projection_source"] or "").startswith("completed_without_date"):
            pef[tid] = None
            psrc[tid] = "completed_without_date→预计完成待补实际日期(不以基线EF冒充)"
            unconf_done.add(tid)
            continue
        anchor_e = _dt(own["projected_finish"]) if own["projected_finish"] else ef[tid]
        pef[tid] = max([anchor_e] + cands)
        if pending_up:
            pend_down.add(tid)
        if propagates and own["projected_finish"]: psrc[tid] = "pace/actual_propagated(自身实测+上游传播)"
        elif propagates: psrc[tid] = "pace/actual_propagated(自身无实测,受上游驱动)"
        elif own["projected_finish"]: psrc[tid] = own["projection_source"]
        else: psrc[tid] = "baseline_passthrough(无实测依据)"
        if pending_up: psrc[tid] += "；上游完成日未确认→本预测待确认(BUG-11)"
        if pred_gap and not pending_up: psrc[tid] += "；部分上游无预测→下限(partial)"
    proj_finish_pred = max([x for x in pef.values() if x], default=None)
    for tid in sched:
        sched[tid]["projected_ef_v2"] = pef[tid].isoformat(sep=" ", timespec="minutes") if pef.get(tid) else None
        sched[tid]["projection_v2_source"] = psrc.get(tid)
    conflicts = time_conflicts(by_id, order)
    non_comp = sorted([k for k, v in sched.items() if not v["computed"]])
    unreli = sorted([k for k, v in sched.items() if v["computed"] and v["confidence"] == "unreliable"])
    n_comp = len(sched) - len(non_comp)
    def _ex(k, why=None):
        return {"task": k, "reason": why or sched[k].get("reason") or "不可算"}
    if n_comp == 0:
        overall = {"level": "none", "note": "全部依赖链不可计算，预计完工无法确定", "excluded": [_ex(k) for k in non_comp]}
    elif non_comp or G["cycle"]:
        overall = {"level": "partial", "note": "预计完工仅覆盖可计算链（不含：" + ",".join(non_comp)
                   + ("；环：" + ",".join(G["cycle"]) if G["cycle"] else "")
                   + ("；不可信链：" + ",".join(unreli) if unreli else "") + "）",
                   "excluded": [_ex(k) for k in non_comp] + [_ex(k, "computed但unreliable") for k in unreli]}
    elif unreli:
        overall = {"level": "computable_with_unreliable",
                   "note": "均可计算，但含幽灵/SF/环污染等不可信链：" + ",".join(unreli) + "，完工日对其不做保证",
                   "excluded": [_ex(k, "unreliable") for k in unreli]}
    else:
        overall = {"level": "full", "note": "全部任务可计算且无不可信/污染链", "excluded": []}
    if unconf_done:
        extra = [{"task": k, "reason": "done_without_actual_date"} for k in sorted(unconf_done)]
        note_add = "；已报完成但缺实际日期: " + ",".join(sorted(unconf_done)) +                    ("；下游待确认: " + ",".join(sorted(pend_down)) if pend_down else "")
        if overall["level"] in ("full", "computable_with_unreliable"):
            overall = {"level": "partial", "note": "完工日期含未确认成分" + note_add,
                       "excluded": overall["excluded"] + extra}
        else:
            overall = dict(overall, note=overall["note"] + note_add, excluded=overall["excluded"] + extra)
    return {"schedule": sched, "overall_projection": overall,
            "project_finish_dynamic": (proj_finish_pred.isoformat(sep=" ", timespec="minutes") if proj_finish_pred else None),
            "anchor": anchor.isoformat(sep=" "), "has_cycle": bool(G["cycle"]),
            "cycle_members": G["cycle"], "cycle_blocked": G["cycle_blocked"],
            "project_finish": proj_finish.isoformat(sep=" ", timespec="minutes"),
            "errors": G["errors"], "warnings": G["warnings"], "conflicts": conflicts,
            "order": order}


# ---------------- part C: struct-guard / update / export / cli ----------------

__test_fail_once__ = False  # selftest hook: simulate first save failure to exercise retry


def validate_structure(project):
    errs = []
    if not isinstance(project, dict) or not isinstance(project.get("tasks"), list):
        return ["root.tasks 缺失或非列表"]
    for i, t in enumerate(project["tasks"]):
        if not isinstance(t, dict) or not isinstance(t.get("id"), str) or not t["id"]:
            errs.append(f"tasks[{i}] 缺 id"); continue
        for f in ("start", "due"):
            v = t.get(f)
            if v not in (None, ""):
                try:
                    datetime.fromisoformat(v)
                except ValueError:
                    errs.append(f"{t['id']}.{f} 非法日期: {v}")
        raw_off = t.get("due_is_official", None)
        _nm = norm_official(raw_off)
        if raw_off is not _nm:
            t["due_is_official"] = _nm
            if not (raw_off is None or isinstance(raw_off, bool) or isinstance(raw_off, str)):
                t.setdefault("issues", []).append(f"due_is_official非法值:{str(raw_off)[:16]}→规范化None(保护,数值不接受)")
            elif isinstance(raw_off, str) and norm_official(raw_off) is None and raw_off.strip() not in ("",):
                low = raw_off.strip().lower()
                if low not in OFFICIAL_YES and low not in OFFICIAL_NO:
                    t.setdefault("issues", []).append(f"due_is_official非法值:{raw_off[:16]}→规范化None(保护)")
        d = t.get("duration_days")
        if d is not None and (not isinstance(d, (int, float)) or d <= 0):
            errs.append(f"{t['id']}.duration_days 非法: {d}")
        for pf in ("progress_user", "progress_planned"):
            pv = t.get(pf)
            if pv is not None and (not isinstance(pv, (int, float)) or not 0 <= pv <= 100):
                errs.append(f"{t['id']}.{pf} 越界: {pv}")
        rv = t.get("remaining_days_user")
        if rv is not None and (not isinstance(rv, (int, float)) or rv < 0):
            errs.append(f"{t['id']}.remaining_days_user 必须≥0（0=合法）: {rv}")
        for j, dep in enumerate(t.get("deps") or []):
            if not isinstance(dep, dict) or "from" not in dep:
                errs.append(f"{t['id']}.deps[{j}] 结构非法"); continue
            if dep.get("type") not in ("FS", "SS", "FF", "SF"):
                errs.append(f"{t['id']}.deps[{j}].type 非法: {dep.get('type')}")
            if dep.get("lag") is not None and not isinstance(dep.get("lag"), (int, float)):
                errs.append(f"{t['id']}.deps[{j}].lag 非数值")
            if "inferred" not in dep:
                dep["inferred"] = True  # 补齐统一结构（兼容旧 JSON 导入）
                errs.append(f"{t['id']}.deps[{j}] 缺 inferred，已按保守 true 补齐")
    return errs


FIELD_MAP = {"start": "start", "due": "due", "duration": "duration_days", "工期": "duration_days",
             "remaining": "remaining_days_user", "剩余工期": "remaining_days_user",
             "actual_start": "actual_start", "实际开始": "actual_start",
             "actual_finish": "actual_finish", "实际完成": "actual_finish",
             "planned": "progress_planned", "计划进度": "progress_planned",
             "progress": "progress_user", "进度": "progress_user", "完成进度": "progress_user",
             "owner": "owner", "负责人": "owner", "status": "status_user", "状态": "status_user",
             "任务状态": "status_user", "deps": "deps", "前置": "deps", "name": "name",
             "official": "due_is_official"}


def apply_sets(project, sets, allow_official_edit=False, official_evidence=None, actor="user"):
    by_id = {t["id"]: t for t in project["tasks"]}
    logs, errors = [], []
    for expr in sets or []:
        if "=" not in expr or "." not in expr.split("=", 1)[0]:
            errors.append(f"patch 语法错误: {expr}"); continue
        left, val = expr.split("=", 1)
        tid, field = left.rsplit(".", 1)
        t = by_id.get(tid.strip())
        if not t:
            errors.append(f"任务不存在: {tid}"); continue
        key = FIELD_MAP.get(field.strip().lower())
        if not key:
            errors.append(f"不支持字段: {field}"); continue
        val = val.strip()
        # ---- BUG-13: 官方截止保护，堵 official=false 绕行 ----
        if key == "due_is_official":
            vtxt = str(val).strip().lower()
            _vsn = norm_official(val)
            newv = _vsn is True
            cur = norm_official(t.get("due_is_official"))
            if newv and cur is not True and not (allow_official_edit and official_evidence):
                errors.append("OFFICIAL_MARK_REQUIRES_AUTH_EVIDENCE: 标记官方(confirmed)一律需要授权与官方证据"
                              "（与当前是否存在 due 无关，杜绝先标后填绕行）")
                continue
            if newv:
                t["official_evidence"] = official_evidence or t.get("official_evidence")
            if cur is True and not newv and not (allow_official_edit and official_evidence):
                errors.append("OFFICIAL_DEMOTE_REQUIRES_AUTH_EVIDENCE: 官方降级/改为未知需授权+新版通知依据")
                continue
            if _vsn is None and vtxt not in OFFICIAL_NO and vtxt != "":
                errors.append("official 值 %r 未识别→将按 None(保护) 存储；合法: true/confirmed/是/y…=True，false/no/否/not/not_official=False，其余(unknown等)=None" % (val[:16],))
        guarded = (key == "due" and (norm_official(t.get("due_is_official")) is True
                   or (t.get("due") is not None and norm_official(t.get("due_is_official")) is None)))
        if guarded:
            if not allow_official_edit:
                tag = "官方硬截止" if norm_official(t.get("due_is_official")) is True else "官方归属未知"
                errors.append(f"OFFICIAL_LOCK: {tid}.{field} 受{tag}保护(现值 {t.get('due_raw')})。"
                              f"系统永不自动改；改动需 --allow-official-edit --official-evidence；"
                              f"确属普通截止可先明确标注 official=否")
                continue
            if not official_evidence:
                errors.append(f"OFFICIAL_EVIDENCE_REQUIRED: 授权修改官方截止必须提供 --official-evidence（如'第三轮通知P.2'），"
                              f"旧值与依据将写入修改记录")
                continue
        old = t.get(key)
        prev_due_snap = {k: t.get(k) for k in ("due", "due_raw", "due_precision", "due_bound")}
        if key == "start":
            v, prec, _ = parse_value_dt(val, end_of_day=False)
            if v is None:
                errors.append(f"值无法解析: {expr}"); continue
            t["start"], t["start_raw"], t["start_precision"] = _iso(v), val, prec  # BUG-14 同步归一
        elif key == "due":
            if _set_due(t, val, source=("official_edit_authorized:" + (official_evidence or "")) if guarded else "user_edit") is None:
                errors.append(f"值无法解析: {expr}"); continue
            if guarded:
                t.setdefault("due_official_history", []).append(
                    {"ts": datetime.now().isoformat(timespec="seconds"),
                     "old": dict(prev_due_snap, official=True),
                     "new": {k: t.get(k) for k in ("due", "due_raw", "due_precision", "due_bound")} | {"official": True},
                     "evidence": official_evidence, "kind": "date_change"})
                t["official_evidence"] = official_evidence or t.get("official_evidence")
        elif key == "duration_days":
            v, derr = parse_dur(val)
            if derr or v is None:
                errors.append(f"工期非法: {expr}" + (f"（{derr}）" if derr else "")); continue
            t["duration_days"], t["duration_source"] = v, "user"
        elif key == "progress_user":
            v, perr = parse_prog(val)
            if perr:
                errors.append(perr); continue
            t["progress_user"] = v
        elif key == "remaining_days_user":
            v, derr2 = parse_remaining(val)
            if derr2 or v is None:
                errors.append(f"剩余工期非法: {expr}" + (f"（{derr2}）" if derr2 else "")); continue
            t["remaining_days_user"] = v
        elif key in ("actual_start", "actual_finish"):
            v, prec, _ = parse_value_dt(val, end_of_day=(key == "actual_finish"))
            if v is None:
                errors.append(f"值无法解析: {expr}"); continue
            t[key] = _iso(v)
        elif key == "progress_planned":
            v, perr2 = parse_prog(val, "planned")
            if perr2:
                errors.append(perr2); continue
            t["progress_planned"] = v
        elif key == "deps":
            t["deps"] = parse_deps(val)  # 统一结构含 inferred 键：修复 export KeyError(BUG-15)
        elif key == "due_is_official":
            prevsnap = {k: t.get(k) for k in ("due", "due_raw", "due_precision", "due_bound")}
            t["due_is_official"] = _vsn
            if t.get("due"):
                t.setdefault("due_official_history", []).append(
                    {"ts": datetime.now().isoformat(timespec="seconds"),
                     "old": dict(prevsnap, official=old), "new": dict(prevsnap, official=t["due_is_official"]),
                     "evidence": official_evidence,
                     "kind": "demote" if (old is True and not t["due_is_official"]) else "mark"})
        else:
            t[key] = val
        project.setdefault("changelog", []).append(
            {"ts": datetime.now().isoformat(timespec="seconds"), "actor": actor, "task": tid,
             "field": key, "old": old if not isinstance(old, (dict, list)) else json.dumps(old, ensure_ascii=False),
             "new": t.get(key) if not isinstance(t.get(key), (dict, list)) else json.dumps(t.get(key), ensure_ascii=False),
             "note": (f"official_edit_authorized; evidence={official_evidence}" if guarded else "")})
        logs.append({"task": tid, "field": key})
    edited = {l["task"] for l in logs}
    downstream = closure_downstream(project["tasks"], edited) - edited
    return {"applied": logs, "errors": errors, "edited": sorted(edited), "recomputed_downstream": sorted(downstream)}


def _truthy_official(val):
    return str(val).strip().lower() in OFFICIAL_TRUTHY or str(val).strip() == "confirmed"


def closure_downstream(tasks, seeds):
    _, succ = successors_map([t for t in tasks])
    out, q = set(), list(seeds)
    while q:
        n = q.pop()
        for m, _d in succ.get(n, []):
            if m not in out:
                out.add(m); q.append(m)
    return out


def build_risks(project, res):
    by_id = {t["id"]: t for t in project["tasks"]}
    sched = res["schedule"]
    risks = []
    for tid, s in sorted(sched.items()):
        t = by_id.get(tid)
        if not t or not s["computed"]:
            continue
        due, ef = _bound(t) or _dt(t["due"]), _dt(s["ef"])
        pjd = _dt(s.get("projected_finish"))
        basis_ef = (pjd or ef)  # 风险口径：优先实测预测，其次基线，来源在 risk_basis 标明
        if due and basis_ef > due:
            dn = closure_downstream(project["tasks"], {tid})
            aff = [{"task": x, "projected_ef": sched.get(x, {}).get("ef"),
                    "status": sched.get(x, {}).get("status_system")} for x in sorted(dn)]
            chain = [x for x in sorted(dn | {tid}) if sched.get(x, {}).get("critical")]
            sug = []
            if norm_official(t.get("due_is_official")) is True:
                sug.append(f"官方硬截止（{t['due_raw']}）不自动改；改动需用户授权+新版通知依据。压缩关键链候选: "
                           f"{','.join(chain) or '先补数据'}")
            else:
                sug.append(f"该截止非官方标注，可评估与主办方/校内协商后移（用户决策）")
            if any(d["inferred"] for d in t["deps"]):
                sug.append("含默认 FS 推断依赖，核实可否 SS/并行以缩短关键链")
            inc = [x for x in sorted({tid} | dn) if not sched.get(x, {}).get("computed")]
            if inc:
                sug.append(f"链上数据不足任务: {','.join(inc)} → 先补工期/日期再复算")
            if any(r.get("confidence") == "provisional" for _, r in ((x, sched.get(x, {})) for x in {tid} | dn)):
                sug.append("关键链含[候选工期/推断依赖]推导值，确认为事实前勿据此执行")
            risks.append({"task": tid, "name": t["name"],
                          "official": (norm_official(t.get("due_is_official"))
                                       if norm_official(t.get("due_is_official")) is not None else "unknown"),
                          "due": t["due"], "due_raw": t["due_raw"],
                          "projected_finish": basis_ef.isoformat(sep=" ", timespec="minutes"),
                          "risk_basis": ("actual_projection" if pjd else "baseline_schedule"),
                          "delay_days": days(due, basis_ef),
                          "overdue_days_measured": s.get("overdue_days_measured"),
                          "affected_downstream": aff, "suggestions": sug})
    return risks


# ---------------- part D: export(+retry) / commands / cli ----------------

REQ_SHEETS = ["任务表-计算", "进度总览", "甘特图", "依赖检查", "风险清单", "修改记录"]


def assert_not_overwrite(out_path, inputs):
    out = Path(out_path).resolve()
    for ip in inputs:
        if ip and Path(str(ip)).resolve() == out:
            print(json.dumps({"fatal": "path_protection", "message": f"输出路径与输入相同: {ip}；原件只读"},
                             ensure_ascii=False)); sys.exit(3)


OFFICIAL_YES = {"true", "confirmed", "是", "yes", "y", "官方", "硬", "硬性"}
OFFICIAL_NO = {"false", "no", "n", "否", "not", "not_official"}


def norm_official(v):
    """BUG-14 唯一内部规范化：→ True/False/None（None=按保护）。
    is-身份判断在前；数值 1/0 与对象统一 None（显式拒绝隐式相等）。"""
    if v is True:
        return True
    if v is False:
        return False
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return None
    if isinstance(v, str):
        t = v.strip().lower()
        if t in OFFICIAL_YES:
            return True
        if t in OFFICIAL_NO:
            return False
    return None


def official_label(v):
    n = norm_official(v)
    return "是" if n is True else ("否" if n is False else "未知（保护）")


def export_xlsx(project, res, risks, out_path, base_xlsx=None):
    """BUG-18/19/20/21：空集'无记录'、逐项复验清单、失败重试(2 次)、日期列双轨展示"""
    global __test_fail_once__
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    out_path = Path(out_path)
    attempts, last_err = [], None
    for k in (1, 2):
        try:
            if base_xlsx and Path(base_xlsx).resolve() != out_path.resolve():
                import shutil
                shutil.copyfile(base_xlsx, out_path)
                wb = openpyxl.load_workbook(out_path)
            else:
                wb = openpyxl.Workbook(); wb.remove(wb.active)
            for nm in REQ_SHEETS:
                if nm in wb.sheetnames:
                    wb.remove(wb[nm])
            if "Sheet" in wb.sheetnames:
                wb.remove(wb["Sheet"])
            hd, fh = Font(bold=True), PatternFill("solid", fgColor="DDEBF7")
            fill = {"task": PatternFill("solid", fgColor="9DC3E6"), "done": PatternFill("solid", fgColor="A9D08E"),
                    "due": PatternFill("solid", fgColor="FF7C80"), "crit": PatternFill("solid", fgColor="FFD966")}
            sched = res["schedule"]; ntasks = len(res["schedule"])
            ws = wb.create_sheet("任务表-计算")
            ws.append(["编号", "任务", "前置(解析)", "开始(原文)", "开始(归一)", "截止(原文/官方)",
                       "截止(归一)", "工期天(来源)", "负责人", "进度(用户)", "进度(计划)", "状态(用户)",
                       "ES", "EF", "LS", "LF", "浮动(天)", "距截止(天)", "关键", "可信度", "系统状态",
                       "计划时间进度%(仅参考)", "剩余天≥0", "预计完成(实测依据)", "完成预测来源", "逾期天(实测)",
                       "官方归属", "问题/待确认"])
            for c in ws[1]:
                c.font = hd; c.fill = fh
            for tid in sorted(sched):
                t, s = res_by_id(project)[tid], sched[tid]
                deps_txt = "; ".join(f"{d['from']}({d['type']}{'+' if (d.get('lag') or 0) >= 0 else ''}{d.get('lag') or 0}d"
                                     f"{'?推断' if d['inferred'] else ''})" for d in t["deps"])
                ws.append([tid, t["name"], deps_txt, t.get("start_raw"), s["es"],
                           (t.get("due_raw") or t.get("due") or "") + ("【官方】" if norm_official(t.get("due_is_official")) is True else ""),
                           s["due_norm"] if "due_norm" in t else t.get("due"),
                           f"{t['duration_days']}({t.get('duration_source', 'user')[:4]})" if t.get("duration_days") else "缺",
                           t["owner"], t["progress_user"], t.get("progress_planned"), t["status_user"],
                           s["es"], s["ef"], s["ls"], s["lf"], s["slack_days"], s["buffer_to_due_days"],
                           "★" if s["critical"] else "", {"exact": "精确可信", "provisional": "含推导(provisional)",
                            "unreliable": "不可信"}[s["confidence"]], s["status_system"],
                           s["progress_time_pct"], s["remaining_days"], s.get("projected_finish"),
                           s.get("projection_source"), s.get("overdue_days_measured"),
                           official_label(t.get("due_is_official")), "; ".join(
                                list(t.get("issues", [])) + ([s["reason"]] if s.get("reason") and not s["computed"] else [])
                                if s["confidence"] != "exact" or s.get("reason") else "")])
            ws2 = wb.create_sheet("进度总览")
            stc = {}
            for s in sched.values():
                stc[s["status_system"]] = stc.get(s["status_system"], 0) + 1
            meta = project.get("meta", {})
            rows2 = [("项目", meta.get("name", "")), ("隔离标记", meta.get("isolation", "unknown")),
                     ("基准日", str(meta.get("today_used", ""))), ("锚点", res["anchor"]),
                     ("预计完工", res["project_finish"]), ("任务数", ntasks),
                     ("循环依赖成员", ",".join(res["cycle_members"]) or "无"),
                     ("被循环阻塞", ",".join(res["cycle_blocked"]) or "无"),
                     ("计划冲突", len(res["conflicts"])), ("截止风险", len(risks)),
                     ("待确认任务", sum(1 for t in project["tasks"] if t.get("issues"))),
                     ("可信(精确)任务", sum(1 for s in sched.values() if s["confidence"] == "exact")),
                     ("整体预测可信度", res["overall_projection"]["level"] if "overall_projection" in res else ""),
                     ("整体预测说明", res["overall_projection"]["note"] if "overall_projection" in res else ""),
                     ("实测预测(task)", sum(1 for s in sched.values() if s.get("projected_finish"))),
                     ("基线预计完工", res["project_finish"]),
                     ("动态预测完工(含上游传播)", res.get("project_finish_dynamic") or "无法确定(见整体预测可信度)"),
                     ("已报完成缺实际日期", sum(1 for s_ in sched.values() if (s_.get("projection_source") or "").startswith("completed_without_date"))),
                     ("无实测依据待确认", sum(1 for s in sched.values() if str(s.get("projection_source", "")).startswith("insufficient")))]
            rows2 += [(f"状态·{k}", v) for k, v in sorted(stc.items())]
            for r in rows2:
                ws2.append(list(r[:2]))
            for c in ws2["A"]:
                c.font = hd
            ws3 = wb.create_sheet("甘特图")
            es_all = [_dt(s["es"]) for s in sched.values()]
            ef_all = [_dt(s["ef"]) for s in sched.values()]
            due_all = [_dt(res_by_id(project)[k]["due"]) for k in sched if res_by_id(project)[k].get("due")]
            begin = min(es_all + due_all + [datetime.now()]).date()
            end = max(ef_all + due_all + [datetime.now()]).date()
            span = (end - begin).days + 1
            step = 1 if span <= 120 else 7
            ncols = len(range(0, span, step))
            ws3.append(["任务", "关键"] + [(begin + timedelta(days=i)).strftime("%m-%d") for i in range(0, span, step)])
            for c in ws3[1]:
                c.font = hd
            filled_cells = 0
            for tid in sorted(sched):
                t, s = res_by_id(project)[tid], sched[tid]
                ws3.append([f"{tid} {t['name'][:10]}", "★" if s["critical"] else ""])
                r_idx = ws3.max_row
                if not s["computed"]:
                    ws3.cell(row=r_idx, column=3).value = f"数据不足({s.get('reason', '')[:12]})"
                    continue
                e0, f0 = _dt(s["es"]).date(), _dt(s["ef"]).date()
                due0 = _dt(t["due"]).date() if t.get("due") else None
                p = t["progress_user"] if t.get("progress_user") is not None else (s["progress_time_pct"] or 0)
                done0 = e0 + timedelta(days=max(int(((f0 - e0).days + 1) * p / 100), 0))
                for i in range(0, span, step):
                    d0 = begin + timedelta(days=i); col = 3 + i // step; g0 = d0 + timedelta(days=step - 1)
                    if due0 and d0 <= due0 <= g0:
                        ws3.cell(row=r_idx, column=col).fill = fill["due"]
                        ws3.cell(row=r_idx, column=col).value = "◆"
                        filled_cells += 1
                    elif d0 <= f0 and e0 <= g0:
                        tgt = fill["done"] if g0 <= done0 else (fill["crit"] if d0 <= done0 <= g0 else fill["task"])
                        ws3.cell(row=r_idx, column=col).fill = tgt; filled_cells += 1
            ws3.column_dimensions["A"].width = 22; ws3.column_dimensions["B"].width = 4
            for i in range(3, ws3.max_column + 1):
                ws3.column_dimensions[get_column_letter(i)].width = 5.2
            ws4 = wb.create_sheet("依赖检查")
            ws4.append(["类型", "详情"])
            for c in ws4[1]:
                c.font = hd
            dep_rows = 0
            for e in res["errors"]:
                ws4.append(["错误", json.dumps(e, ensure_ascii=False)]); dep_rows += 1
            for w in res["conflicts"]:
                ws4.append(["计划冲突", json.dumps(w, ensure_ascii=False)]); dep_rows += 1
            for t in project["tasks"]:
                for d in t["deps"]:
                    if d["inferred"] or d.get("unparsed"):
                        ws4.append(["依赖待确认", f"{t['id']} ← {d['from']}（{d['type']}{'/解析回退' if d.get('unparsed') else '/类型未标明'}）"]); dep_rows += 1
            for warr in res["warnings"]:
                ws4.append(["告警", json.dumps(warr, ensure_ascii=False)]); dep_rows += 1
            if dep_rows == 0:
                ws4.append(["无记录", "依赖结构未发现问题"])
            ws5 = wb.create_sheet("风险清单")
            ws5.append(["任务", "官方（三态，源自due_is_official）", "截止(原文)", "预计完成",
                        "预计超期(天)※", "受影响下游", "调整建议(官方截止不自动改)"])
            ws5.append(["※注", "confirmed→是；not_official→否；unknown·null·未识别值→未知（保护）",
                        "", "", "指预计完成超过计划截止的天数，不代表已实际逾期（实际口径见任务表逾期天实测列）", "", ""])
            ws5["A1"].font = hd; ws5["B1"].font = hd
            for c in ws5[1]:
                c.font = hd
            if not risks:
                ws5.append(["无记录", "预计完成均在各自截止之内"])
            for r in risks:
                ws5.append([f"{r['task']} {r['name']}", official_label(r["official"]), r.get("due_raw") or r["due"],
                            r["projected_finish"], r["delay_days"],
                            "; ".join(f"{a['task']}({a['projected_ef']},{a['status']})" for a in r["affected_downstream"]),
                            " | ".join(r["suggestions"])])
            for w, col in [(20, "A"), (4, "B"), (20, "C"), (20, "D"), (8, "E"), (36, "F"), (66, "G")]:
                ws5.column_dimensions[col].width = w
            ws6 = wb.create_sheet("修改记录")
            ws6.append(["时间", "操作者", "任务", "字段", "旧值", "新值", "备注/依据"])
            for c in ws6[1]:
                c.font = hd
            if not project.get("changelog"):
                ws6.append(["无记录", "本副本尚未发生用户修改"])
            for e in project.get("changelog", []):
                ws6.append([e["ts"], e["actor"], e["task"], e["field"], str(e["old"]), str(e["new"]), e.get("note", "")])
            for sh in (ws, ws4, ws6):
                for i in range(1, min(sh.max_column, 24) + 1):
                    sh.column_dimensions[get_column_letter(i)].width = 13
            if __test_fail_once__:
                __test_fail_once__ = False
                raise RuntimeError("SIMULATED_SAVE_FAILURE(自测钩子)")
            wb.save(out_path)
            # ---- BUG-19: 逐项复验 ----
            chk = openpyxl.load_workbook(out_path)
            checks = []
            def add(item, ok, got):
                checks.append({"item": item, "ok": bool(ok), "got": got})
            add("文件字节>0", out_path.stat().st_size > 0, out_path.stat().st_size)
            add("六表齐全", all(n in chk.sheetnames for n in REQ_SHEETS), chk.sheetnames)
            add("任务表行数=任务数+1", chk["任务表-计算"].max_row == ntasks + 1,
                [chk["任务表-计算"].max_row, ntasks + 1])
            add("甘特列数=时间格+2", chk["甘特图"].max_column == ncols + 2,
                [chk["甘特图"].max_column, ncols + 2])
            add("首任务ES非空", bool(chk["任务表-计算"].cell(row=2, column=13).value), chk["任务表-计算"].cell(row=2, column=13).value)
            e2v = chk["风险清单"].cell(row=2, column=5).value
            b2v = chk["风险清单"].cell(row=2, column=2).value
            add("风险注释行E2/B2为纯文本(不以=开头)且内容完整",
                isinstance(e2v, str) and isinstance(b2v, str) and not e2v.startswith("=") and not b2v.startswith("=")
                and "不代表已实际逾期" in e2v and "unknown" in b2v and "未知（保护）" in b2v,
                (str(e2v)[:28], str(b2v)[:28]))
            add("甘特有填色/标注", filled_cells > 0 or any(
                "数据不足" in str(chk["甘特图"].cell(row=r, column=3).value or "") for r in range(2, chk["甘特图"].max_row + 1)), filled_cells)
            for nm in ["风险清单", "依赖检查", "修改记录"]:
                add(f"{nm}行数≥2(含'无记录'策略)", chk[nm].max_row >= 2, chk[nm].max_row)
            rows_map = {n: (chk[n].max_row if n in chk.sheetnames else -1) for n in REQ_SHEETS}
            ok_all = all(c["ok"] for c in checks)
            attempts.append({"attempt": k, "ok": ok_all, "checks": checks, "rows": rows_map})
            chk.close()
            if ok_all:
                return {"file": str(out_path), "bytes": out_path.stat().st_size,
                        "attempts": attempts, "ok": True, "sheets": rows_map}
            last_err = "verify_failed"
        except Exception as ex:  # 重试一次
            last_err = str(ex)
            attempts.append({"attempt": k, "ok": False, "error": last_err})
            if out_path.exists():
                try:
                    out_path.unlink()
                except OSError:
                    pass
    return {"file": str(out_path), "attempts": attempts, "ok": False, "fatal": "export_failed",
            "message": "两次导出/复验均失败，未交付该文件", "last_error": last_err}


def res_by_id(project):
    return {t["id"]: t for t in project["tasks"]}


def fatal(msg, code=2):
    print(json.dumps({"fatal": msg}, ensure_ascii=False), file=sys.stdout); sys.exit(code)


def summarize(project, res, risks):
    return {"task_count": len({t['id'] for t in project['tasks']}), "anchor": res["anchor"],
            "project_finish": res["project_finish"], "has_cycle": res["has_cycle"],
            "cycle_members": res["cycle_members"], "cycle_blocked": res["cycle_blocked"],
            "errors": res["errors"], "conflicts": res["conflicts"], "warnings": res["warnings"],
            "overall_projection": res.get("overall_projection"),
            "project_finish_dynamic": res.get("project_finish_dynamic"),
            "risks": risks, "per_task": {k: v for k, v in sorted(res["schedule"].items())}}


def cmd_analyze(a):
    import openpyxl
    try:
        wb = openpyxl.load_workbook(a.xlsx, data_only=True)
    except FileNotFoundError:
        fatal(f"文件不存在: {a.xlsx}")
    except Exception as ex:
        fatal(f"xlsx 无法打开: {ex}")
    try:
        data = load_xlsx(a.xlsx, a.sheet)
    except ValueError as ex:
        fatal(str(ex))
    today = date.fromisoformat(a.today) if a.today else date.today()
    project = {"schema_version": 1, "meta": {
        "project_id": re.sub(r"\W+", "-", Path(a.xlsx).stem)[:40], "name": a.project_name or Path(a.xlsx).stem,
        "isolation": a.isolation, "source_files": [str(Path(a.xlsx).resolve())],
        "created_at": datetime.now().isoformat(timespec="seconds"), "today_used": str(today)},
        "anchor_date": a.anchor, "tasks": data["tasks"], "changelog": []}
    errs = validate_structure(project)
    res = cpm(project, today)
    risks = build_risks(project, res)
    if a.out_json:
        assert_not_overwrite(a.out_json, [a.xlsx])
        Path(a.out_json).write_text(json.dumps(project, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"mode": "analyze", "selected_sheet": data["sheet"], "header_row": data["header_row"],
                      "headers": data["headers_raw"], "sheets_survey": data["sheets_survey"],
                      "structure_errors": errs, "row_warnings": data["row_warnings"],
                      "summary": summarize(project, res, risks), "project_saved": a.out_json},
                     ensure_ascii=False, indent=1))


def cmd_update(a):
    jp = Path(a.json)
    if not jp.exists():
        fatal(f"JSON 不存在: {jp}")
    try:
        project = json.loads(jp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as ex:
        fatal(f"JSON 解析失败: {ex}")
    errs = validate_structure(project)
    if errs:
        fatal("项目结构非法: " + "; ".join(errs[:6]))
    today = date.fromisoformat(a.today) if a.today else date.today()
    up = apply_sets(project, a.sets, a.allow_official_edit, a.official_evidence)
    res = cpm(project, today)
    risks = build_risks(project, res)
    project["meta"]["updated_at"] = datetime.now().isoformat(timespec="seconds")
    project["meta"]["today_used"] = str(today)
    outj = a.out_json or (re.sub(r"\.json$", "", str(jp)) + ".updated.json")
    inputs = [jp] + project.get("meta", {}).get("source_files", []) + ([a.base_keep_input] if a.base_keep_input else [])
    if Path(outj).resolve() == jp.resolve() and not a.inplace:
        fatal("默认不覆盖原 JSON；覆盖请加 --inplace", 3)
    assert_not_overwrite(outj, inputs)
    Path(outj).write_text(json.dumps(project, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"mode": "update", **up, "summary": summarize(project, res, risks), "json_saved": outj},
                     ensure_ascii=False, indent=1))


def cmd_export(a):
    jp = Path(a.json)
    if not jp.exists():
        fatal(f"JSON 不存在: {jp}")
    try:
        project = json.loads(jp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as ex:
        fatal(f"JSON 解析失败: {ex}")
    errs = validate_structure(project)
    if errs:
        fatal("项目结构非法: " + "; ".join(errs[:6]))
    today = date.fromisoformat(a.today) if a.today else date.today()
    inputs = [jp, a.base_xlsx] + project.get("meta", {}).get("source_files", [])
    assert_not_overwrite(a.out_xlsx, inputs)
    res = cpm(project, today)
    risks = build_risks(project, res)
    rep = export_xlsx(project, res, risks, a.out_xlsx, a.base_xlsx)
    print(json.dumps({"mode": "export", "verify": rep, "ok": rep["ok"],
                      "official_locked": [t["id"] for t in project["tasks"] if norm_official(t.get("due_is_official")) is True]},
                     ensure_ascii=False, indent=1))
    if not rep["ok"]:
        sys.exit(4)


def cmd_check(a):
    jp = Path(a.json)
    if not jp.exists():
        fatal(f"JSON 不存在: {jp}")
    try:
        project = json.loads(jp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as ex:
        fatal(f"JSON 解析失败: {ex}")
    errs = validate_structure(project)
    if errs:  # 结构非法时不做排期计算，避免脏数据产生看似精确的日期
        print(json.dumps({"mode": "check", "structure_errors": errs, "summary": None,
                          "note": "结构校验未通过，已跳过排期计算"}, ensure_ascii=False, indent=1))
        return
    today = date.fromisoformat(a.today) if a.today else date.today()
    res = cpm(project, today)
    risks = build_risks(project, res)
    print(json.dumps({"mode": "check", "structure_errors": [],
                      "summary": summarize(project, res, risks)}, ensure_ascii=False, indent=1))



# ---------------- interop (item-6): zst-interop/1 两技能标准接口 ----------------

INTEROP_INTERFACE = "zst-interop/1"


def to_interop(project):
    meta = project.get("meta", {})
    nodes, tasks = [], []
    for t in project["tasks"]:
        nid = None
        if t.get("due"):
            of = {"是": "confirmed", "否": "not"}.get(official_label(t.get("due_is_official")), "unknown")
            nid = f"N{len(nodes) + 1:02d}"
            ev = str(t.get("official_evidence") or "").strip() or None  # BUG-09：仅官方证据字段
            nodes.append({"node_id": nid, "label": t["name"] or t["id"], "official": of,
                          "time_raw": t.get("due_raw") or t["due"],
                          "time_normalized": t.get("due"), "time_bound": t.get("due_bound"),
                          "precision": t.get("due_precision"), "evidence": ev,
                          "evidence_required": of != "not" and not ev})
            if nodes[-1]["official"] == "confirmed" and not ev:
                nodes[-1]["official"] = "unknown"  # BUG-07/02：仅处理自建节点；confirmed+null 绝不出门
        tasks.append({"id": t["id"], "name": t["name"], "deps": [dict(d) for d in t["deps"]],
                      "planned_start_raw": t.get("start_raw") or t.get("start"),
                      "planned_start": t.get("start"),
                      "official_node_ref": [nid] if nid else [],
                      "duration_days": t.get("duration_days"),
                      "duration_source": t.get("duration_source"),
                      "candidate_duration_days": (t.get("duration_days") if
                          t.get("duration_source") == "derived_from_planned_window_pending" else None),
                      "material_ref": t.get("material_ref", []), "risk_ref": t.get("risk_ref", []),
                      "owner": t.get("owner"), "progress_user": t.get("progress_user"),
                      "status_user": t.get("status_user"), "evidence": t.get("notes")})
    return {"interface": INTEROP_INTERFACE, "schema_version": 1,
            "project_id": meta.get("project_id"), "isolation": meta.get("isolation", "unknown"),
            "competition": {"name": meta.get("name"), "source_files": meta.get("source_files", []),
                            "organizer": meta.get("organizer")},
            "official_nodes": nodes, "tasks": tasks,
            "generated_at": datetime.now().isoformat(timespec="seconds")}


def from_interop(obj, source_path):
    errs = []
    if obj.get("interface") != INTEROP_INTERFACE:
        errs.append(f"unsupported interface: {obj.get('interface')}→拒绝导入(zst-interop/1 only)")
    nodes = {n["node_id"]: n for n in obj.get("official_nodes", [])}
    tasks = []
    for it in obj.get("tasks", []):
        t = {"id": str(it["id"]), "name": it.get("name", ""),
             "deps": [dict(d, inferred=d.get("inferred", True)) if isinstance(d, dict)
                      else {"from": str(d), "type": "FS", "lag": 0.0, "inferred": True, "unparsed": False}
                      for d in it.get("deps", [])],
             "start": it.get("planned_start"),
             "start_raw": it.get("planned_start_raw") or it.get("planned_start") or "",
             "start_precision": "time" if it.get("planned_start") else None,
             "owner": it.get("owner", ""), "progress_user": it.get("progress_user"),
             "status_user": it.get("status_user"), "source": "interop",
             "material_ref": it.get("material_ref", []), "risk_ref": it.get("risk_ref", []),
             "notes": it.get("evidence", ""), "issues": [], "row": None,
             "duration_days": it.get("duration_days"),
             "duration_source": it.get("duration_source") or "interop"}
        if t["duration_days"] is None and it.get("candidate_duration_days"):
            t["duration_days"] = it["candidate_duration_days"]
            t["duration_source"] = "derived_from_planned_window_pending"
            t["issues"].append("candidate_duration_from_planner→待确认")
        if not it.get("planned_start"):
            t["issues"].append("missing_start→待确认")
        refs = [r for r in it.get("official_node_ref", []) if r in nodes]
        n0 = nodes[refs[0]] if refs else None
        if n0 and (n0.get("time_normalized") or n0.get("time_raw")):
            t["due_raw"] = str(n0.get("time_raw") or n0.get("time_normalized"))
            prec = n0.get("precision"); norm = n0.get("time_normalized")
            if prec == "date":
                base = _dt(norm) or _dt(t["due_raw"])
                if base is None:
                    _set_due(t, t["due_raw"], source="interop_import_fallback_parse")
                else:
                    b = base.replace(hour=23, minute=59, second=59)
                    t["due"] = _iso(b); t["due_bound"] = _iso(b + timedelta(seconds=1))
                    t["due_precision"] = "date"
            elif prec == "time":
                nn = _dt(norm) or _dt(t["due_raw"])
                if nn is None:
                    _set_due(t, t["due_raw"], source="interop_import_fallback_parse")
                else:
                    t["due"] = _iso(nn); t["due_bound"] = n0.get("time_bound") or _iso(nn)
                    t["due_precision"] = "time"
            else:
                _set_due(t, t["due_raw"] or norm, source="interop_import_precision_inferred")
                t.setdefault("issues", []).append("interop_precision_missing→推断(待确认)")
            ofc = n0.get("official")
            ev_raw = n0.get("evidence")
            ev_ok = bool(ev_raw) and (
                bool(re.search(r"(通知|附件|公告|批复|条款|页|P\.|p\.|邮件|邮箱?|官网|截图|证据|依据|盖章)", str(ev_raw)))
                or (isinstance(ev_raw, dict) and ev_raw.get("source") and ev_raw.get("locator")))
            if ofc == "confirmed":
                if ev_ok:
                    t["due_is_official"] = True
                    t["official_evidence"] = ev_raw if isinstance(ev_raw, str) else json.dumps(ev_raw, ensure_ascii=False)
                else:
                    t["due_is_official"] = None
                    t["issues"].append(f"interop_confirmed_evidence_invalid:{str(ev_raw)[:36]}→unknown(备注类文字不能充当证据)")
            elif ofc == "not":
                t["due_is_official"] = False
            else:
                t["due_is_official"] = None
                t["issues"].append("interop_official_unknown→按保护处理")
        else:
            t.update({"due": None, "due_raw": "", "due_precision": None, "due_bound": None})
            t["due_is_official"] = None
            t["issues"].append("no_official_node_ref→截止归属未知(不以计划日期推断官方)")
        tasks.append(t)
    iso = obj.get("isolation") or "unknown"
    project = {"schema_version": 1, "meta": {
        "project_id": obj.get("project_id") or "imported-project",
        "name": (obj.get("competition") or {}).get("name") or "导入项目",
        "isolation": iso, "source_files": [str(source_path)],
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "imported_via": INTEROP_INTERFACE},
        "anchor_date": None, "tasks": tasks, "changelog": []}
    return project, errs


def cmd_interop(a):
    if a.export:
        jp = Path(a.json)
        if not jp.exists():
            fatal(f"JSON 不存在: {jp}")
        project = json.loads(jp.read_text(encoding="utf-8"))
        obj = to_interop(project)
        assert_not_overwrite(a.out, [jp])
        Path(a.out).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"mode": "interop", "action": "export", "out": str(a.out),
                          "official_nodes": len(obj["official_nodes"]), "tasks": len(obj["tasks"]),
                          "evidence_required_nodes": sum(1 for n in obj["official_nodes"] if n["evidence_required"])},
                         ensure_ascii=False))
    else:
        ip = Path(a.import_file)
        if not ip.exists():
            fatal(f"接口文件不存在: {ip}")
        obj = json.loads(ip.read_text(encoding="utf-8"))
        project, errs = from_interop(obj, ip)
        if a.isolation:
            project["meta"]["isolation"] = a.isolation
        if errs:
            fatal("; ".join(errs))
        outj = a.out_json or re.sub(r"\.json$", "", str(ip)) + ".project.json"
        assert_not_overwrite(outj, [ip])
        Path(outj).write_text(json.dumps(project, ensure_ascii=False, indent=1), encoding="utf-8")
        today = date.fromisoformat(a.today) if a.today else date.today()
        res = cpm(project, today)
        print(json.dumps({"mode": "interop", "action": "import", "out_json": str(outj),
                          "isolation": project["meta"]["isolation"],
                          "official_true_tasks": [t["id"] for t in project["tasks"] if norm_official(t.get("due_is_official")) is True],
                          "unknown_protected": [t["id"] for t in project["tasks"] if norm_official(t.get("due_is_official")) is None and t.get("due")],
                          "summary": summarize(project, res, build_risks(project, res))},
                         ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("analyze"); p1.add_argument("--xlsx", required=True); p1.add_argument("--sheet")  # 自动定位见 pick_sheet
    p1.add_argument("--out-json"); p1.add_argument("--today"); p1.add_argument("--anchor")
    p1.add_argument("--project-name"); p1.add_argument("--isolation", choices=["real", "simulation", "unknown"], default="unknown")
    p1.set_defaults(fn=cmd_analyze)
    p2 = sub.add_parser("update"); p2.add_argument("--json", required=True); p2.add_argument("--set", dest="sets", action="append")
    p2.add_argument("--out-json"); p2.add_argument("--inplace", action="store_true"); p2.add_argument("--today")
    p2.add_argument("--allow-official-edit", action="store_true"); p2.add_argument("--official-evidence")
    p2.add_argument("--base-keep-input")
    p2.set_defaults(fn=cmd_update)
    p3 = sub.add_parser("export"); p3.add_argument("--json", required=True); p3.add_argument("--out-xlsx", required=True)
    p3.add_argument("--base-xlsx"); p3.add_argument("--today")
    p3.set_defaults(fn=cmd_export)
    p4 = sub.add_parser("check"); p4.add_argument("--json", required=True); p4.add_argument("--today")
    p4.set_defaults(fn=cmd_check)
    p5 = sub.add_parser("interop")
    p5.add_argument("--export", action="store_true"); p5.add_argument("--json"); p5.add_argument("--out")
    p5.add_argument("--import-file", dest="import_file"); p5.add_argument("--out-json"); p5.add_argument("--today")
    p5.add_argument("--isolation", choices=["real", "simulation", "unknown"])
    p5.set_defaults(fn=cmd_interop)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as ex:
        fatal(f"未捕获异常已拦截: {type(ex).__name__}: {ex}")

