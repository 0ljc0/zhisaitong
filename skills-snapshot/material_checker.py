#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""material-compliance v0.3.0 —— 材料齐全性、格式初检与视频参数实测（内容细查下一轮）。

v0.3.0（视频实测）：
  文件名+扩展名匹配时保留原 status=submitted，新增 local_match=本地已匹配；
  视频项另用 video_check 单列 passed/failed/pending/not_applicable，由 ffprobe 读取
  可打开性、时长、文件大小、分辨率、封装/编码；不达标写实测值/要求值/补件建议；
  缺 ffprobe、文件不可解析、通知未明确时待确认；匿名/签章仅提示人工复核。
  兼容旧接口：原 status/missing_effective 语义不变，仅追加字段。

v0.2.0（F-1 / F-4 修复）：
  F-1 显式材料类型：每项带 is_file_material = yes/no/unknown。
      yes=文件项（参与缺失/已提交判定）；no=线上流程项；unknown=无法判定→汇总显示待确认。
      来源优先级：--material-types 文件 > planner-manifest.materials / materials_evidence > 文本推断。
  F-4 允许格式收窄：每项带 allowed_formats / allowed_exts / allowed_group。
      通知写明“格式为MP4”时只接受 .mp4；只有 .mov 判 format_mismatch_pending，不记 submitted。
  接口保持：manifest / check / link；结果经 link 写回 env.materials 与 env.materials_summary。

原则：确定性扫描+显式匹配；无材料目录=待提交清单；证据与归属未知一律待确认，不臆断。
零外部操作：绝不上传/提交/发送邮件。
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys
from datetime import date, datetime
from pathlib import Path

VERSION = "0.3.1"

# ---- v0.3.0 视频参数检查（ffprobe）----
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".flv", ".wmv"}
RES_PRESETS = {"360": (640, 360), "480": (854, 480), "720": (1280, 720),
               "1080": (1920, 1080), "1440": (2560, 1440), "2160": (3840, 2160)}
MANUAL_REVIEW_PATTERNS = [
    ("匿名", re.compile(r"匿名|不得出现.{0,30}(?:姓名|院系|身份|单位)|透露个人身份")),
    ("签章", re.compile(r"签字|签章|盖章|公章|签名|骑缝章")),
]

# 具体词=可确证归属；泛词/扩展名=只能提示候选，绝不自动 submitted（v0.1.2 起）
GENERIC_TOKENS = {"视频", "video", "mp4", "pdf", "word", "docx", "演示", "附件", "数据", "材料"}
WEAK_FOR_MATERIAL = {"视频", "数据", "材料", "附件", "演示"}
# 通用词：只能产生候选，不能单独确证归属（v1.1.1）
BROAD_TOKENS = {"作品", "报名", "说明", "材料", "视频", "数据", "附件", "演示",
                "评审", "支撑", "论文", "缴费", "答辩", "信息", "文件", "设计", "开发"}

# ---- F-1 类型推断词表（仅在清单没有显式字段时兜底）----
STRONG_FILE = re.compile(
    r"说明书|论文|演示视频|视频|开发文件|压缩包|报名表|承诺书|支撑材料|作品|设计书|报告|"
    r"扫描件|盖章|凭证|截图|PPT|PDF|Word|附件包")
ONLINE = re.compile(r"填报|阅读|入群|加入.{0,6}群|扫码|二维码|缴纳|缴费|报名费|线上办理|平台内")

# ---- F-4 允许格式词表 ----
EXT_ALIASES = {
    "pdf": {".pdf"}, "doc": {".doc"}, "docx": {".docx"}, "word": {".doc", ".docx"},
    "mp4": {".mp4"}, "mov": {".mov"}, "mkv": {".mkv"}, "avi": {".avi"},
    "zip": {".zip"}, "rar": {".rar"}, "7z": {".7z"}, "tar": {".tar"}, "gz": {".gz"},
    "ppt": {".ppt"}, "pptx": {".pptx"}, "xls": {".xls"}, "xlsx": {".xlsx"},
    "jpg": {".jpg", ".jpeg"}, "jpeg": {".jpg", ".jpeg"}, "png": {".png"},
}
EXT_SCAN = re.compile(
    r"(?<![a-z0-9])(pdf|docx?|mp4|mov|mkv|avi|zip|rar|7z|pptx?|xlsx?|jpe?g|png)(?![a-z0-9])")
GROUP_ALIASES = {"video": "video", "视频": "video", "archive": "archive", "压缩包": "archive"}
ANY_WORDS = {"any", "*", "任意", "不限"}

EXT_GROUPS = {"word": {".doc", ".docx"}, "pdf": {".pdf"}, "video": {".mp4", ".mov", ".mkv", ".avi"},
              "archive": {".zip", ".rar", ".7z", ".tar", ".gz"}}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def dnorm(off):
    if off is None:
        return None, None
    if isinstance(off, (datetime, date)):
        d = off if isinstance(off, date) and not isinstance(off, datetime) else off.date()
        return d, "date"
    m = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", str(off))
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))), "date"
    return None, None


def norm_type(v):
    """yes/no/unknown 归一。"""
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("yes", "y", "true", "1", "是", "文件", "file"):
        return "yes"
    if s in ("no", "n", "false", "0", "否", "非文件", "process", "online", "线上"):
        return "no"
    if s in ("unknown", "?", "待确认", "不确定", ""):
        return "unknown"
    return "unknown"


def infer_is_file(name, fmt):
    """无显式字段时的保守推断，返回 (yes/no/unknown, 依据)。"""
    nm, ft = name or "", fmt or ""
    if re.search(r"非文件项|线上办理|非上传件", ft):
        return "no", "inferred-format-online"
    has_file = bool(STRONG_FILE.search(nm)) or bool(EXT_SCAN.search(ft))
    online = bool(ONLINE.search(nm))
    if online and not has_file:
        return "no", "inferred-name-online"
    if online and has_file:
        return "unknown", "inferred-conflict-file-vs-online"
    if has_file:
        return "yes", "inferred-name"
    if EXT_SCAN.search(ft):
        return "yes", "inferred-format"
    return "unknown", "inferred-undetermined"


def parse_formats(value):
    """把显式 allowed_formats 或格式要求文本解析为 {exts, group, any, tokens}；无法解析→None。"""
    if value is None:
        return None
    vals = value if isinstance(value, (list, tuple)) else [value]
    exts, group, any_flag, tokens = set(), None, False, []
    for v in vals:
        s = str(v).strip()
        if not s:
            continue
        low = s.lower()
        if low in ANY_WORDS:
            any_flag = True
            tokens.append("any")
            continue
        found = False
        for m in EXT_SCAN.finditer(low):
            k = m.group(1)
            e = EXT_ALIASES.get(k)
            if e:
                exts |= e
                tokens.append(k)
                found = True
        if "word" in low:
            exts |= EXT_ALIASES["word"]
            tokens.append("word")
            found = True
        if not found:
            for word, g in GROUP_ALIASES.items():
                if word in low:
                    group = group or g
                    tokens.append(word)
                    found = True
                    break
    if exts:
        return {"exts": sorted(exts), "group": None, "any": False, "tokens": sorted(set(tokens))}
    if group:
        return {"exts": [], "group": group, "any": False, "tokens": sorted(set(tokens))}
    if any_flag:
        return {"exts": [], "group": None, "any": True, "tokens": ["any"]}
    return None


def _as_num(v):
    """显式登记值容错：数字或带单位字符串。"""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"(\d+(?:\.\d+)?)", str(v))
    return float(m.group(1)) if m else None


def _to_mb(value, unit):
    u = (unit or "").lower()
    return value * 1024.0 if u in ("g", "gb") else value


def _video_req_shape(req):
    """补齐 specified / unspecified，供报告与汇总直接使用。"""
    labels = {"container": "封装格式", "duration": "时长", "size": "文件大小", "resolution": "分辨率"}
    req["specified"] = {
        "container": bool(req.get("container")),
        "duration": bool(req.get("duration_rule_pending")) or
                    (req.get("max_duration_sec") is not None or req.get("min_duration_sec") is not None),
        "size": req.get("max_size_mb") is not None,
        "resolution": req.get("min_width") is not None,
    }
    req["unspecified"] = [labels[k] for k, v in req["specified"].items() if not v]
    return req


def _fmt_sec(sec):
    """秒数显示：整数不带小数，1.7 保留 1.7（不四舍五入成 2）。"""
    if sec is None:
        return ""
    try:
        v = float(sec)
    except (TypeError, ValueError):
        return str(sec)
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else f"{v:g}"


_DUR_MIN_CUE = re.compile(r"不少于|不低于|不小于|至少|≥|>=|以上|at\s*least|min(?:imum)?", re.I)
_DUR_MAX_CUE = re.compile(r"不超过|不得超过|不高于|≤|<=|(?<!不)少于|最多|最长|以内|以下|within|max(?:imum)?", re.I)


def _duration_direction(context, num_start=0):
    """从时长数字前后文判断上限/下限。

    同一句里可能同时出现“不少于 5 分钟且不超过 8 分钟”：按离数字最近的
    方向词判定，而不是看到两个方向词就判歧义。"""
    context = context or ""
    before, after = context[:num_start], context[num_start:]
    best = None  # (distance, kind)
    for kind, cue in (("min", _DUR_MIN_CUE), ("max", _DUR_MAX_CUE)):
        for m in cue.finditer(before):
            d = num_start - m.start()
            if best is None or d < best[0]:
                best = (d, kind)
    if best is not None:
        return best[1]
    head = after[:8]
    if re.search(r"及以上|以上", head):
        return "min"
    if re.search(r"以内|以下|之内", head):
        return "max"
    return "max"  # 仅写“时长5分钟”时沿用旧的保守上限口径


def parse_video_requirements(text):
    """从通知原文/格式要求文本解析视频参数；只认明文，不推断未写项。"""
    t = text or ""
    low = t.lower()
    req = {"container": [], "max_duration_sec": None, "min_duration_sec": None,
           "max_size_mb": None, "min_width": None, "min_height": None,
           "resolution_label": None, "notes": [], "source": "notice-text"}
    if re.search(r"(?<![a-z])mp4(?![a-z])", low) or "mpeg-4" in low:
        req["container"] = ["mp4"]
    # 时长：先识别“5 到 8 分钟 / 5-8分钟 / 5分钟至8分钟”的区间写法；
    # 否则逐个“数字+分钟/秒”按最近的方向词累积上下限（支持“不少于5分钟且不超过8分钟”）。
    unit_pat = r"(分钟|分|min(?:ute)?s?|秒|s(?:ec(?:ond)?s?)?)"
    range_re = re.compile(r"(\d+(?:\.\d+)?)\s*" + unit_pat + r"?\s*(?:到|至|~|～|—|－|-)\s*"
                          r"(\d+(?:\.\d+)?)\s*" + unit_pat, re.I)
    range_hit = False
    for m in range_re.finditer(t):
        # 上下限各自换算：30 秒到 10 分钟 = 30–600 秒；1 分钟到 90 秒 = 60–90 秒。
        u1 = (m.group(2) or "").lower()
        u2 = (m.group(4) or "").lower()
        u1 = u1 or u2
        u2 = u2 or u1
        f1 = 60.0 if u1.startswith(("分", "min")) else 1.0
        f2 = 60.0 if u2.startswith(("分", "min")) else 1.0
        mn = float(m.group(1)) * f1
        mx = float(m.group(3)) * f2
        if mn > mx:
            req["duration_rule_pending"] = True
            req["duration_rule_text"] = f"{_fmt_sec(mn)}–{_fmt_sec(mx)}s"
            req["notes"].append(
                f"时长区间换算后下限 {_fmt_sec(mn)}s 大于上限 {_fmt_sec(mx)}s，规则待确认")
        else:
            req["min_duration_sec"] = mn
            req["max_duration_sec"] = mx
        range_hit = True
        break
    if not range_hit:
        dur_re = re.compile(r"(\d+(?:\.\d+)?)\s*" + unit_pat + r"(?![a-z])", re.I)
        for m in dur_re.finditer(t):
            # 跳过时刻写法（如“18时30分”）中的“30分”，避免把时间当视频时长。
            if re.search(r"[时点]\s*$", t[max(0, m.start() - 4):m.start()]):
                continue
            start = max(0, m.start() - 16)
            ctx = t[start: min(len(t), m.end() + 12)]
            direction = _duration_direction(ctx, m.start() - start)
            val = float(m.group(1))
            unit = m.group(2).lower()
            sec = val * 60.0 if unit.startswith(("分", "min")) else val
            if direction == "min":
                req["min_duration_sec"] = max(req["min_duration_sec"] or 0.0, sec)
            elif direction == "max":
                req["max_duration_sec"] = min(req["max_duration_sec"] or sec, sec)
            else:
                req["notes"].append(f"时长“{m.group(0)}”同时含上下限措辞，含义不明，需人工确认")
    sm = None
    for pat in [
        r"(?:文件大小|大小|体积|size)[^。；;\n]{0,16}?(?:不超过|不得超过|≤|<=|少于|最多|最大|max(?:imum)?)?\s*(\d+(?:\.\d+)?)\s*(gb|g|mb|m|兆)(?![a-z0-9])",
        r"(?:不超过|不得超过|≤|<=|少于|最多|最大|max(?:imum)?)\s*(\d+(?:\.\d+)?)\s*(gb|g|mb|m|兆)(?![a-z0-9])",
        r"(\d+(?:\.\d+)?)\s*(gb|g|mb|m|兆)(?![a-z0-9])\s*(?:以内|以下|之内|max)?",
    ]:
        sm = re.search(pat, low)
        if sm:
            break
    if sm:
        req["max_size_mb"] = _to_mb(float(sm.group(1)), sm.group(2))
    rm = re.search(r"(?:分辨率|resolution)?[^。；;\n]{0,10}?(?:不低于|不小于|≥|>=|至少|及以上|以上)?\s*(\d{3,4})\s*[x×]\s*(\d{3,4})", low)
    if rm:
        req["min_width"], req["min_height"] = int(rm.group(1)), int(rm.group(2))
        req["resolution_label"] = f"{req['min_width']}x{req['min_height']}"
    else:
        rm = re.search(r"(\d{3,4})\s*[pP](?![a-zA-Z0-9])", t)
        if rm:
            key = rm.group(1)
            if key in RES_PRESETS:
                req["min_width"], req["min_height"] = RES_PRESETS[key]
                req["resolution_label"] = f"{key}P"
            else:
                req["resolution_label"] = f"{key}P"
                req["notes"].append(f"无法识别的分辨率档位 {key}P，需人工确认")
    if req["min_width"] is None:
        m = re.search(r"(?<![a-z0-9])(4k|2160p|2k|1440p)(?![a-z0-9])", low)
        if m:
            key = "2160" if m.group(1) in ("4k", "2160p") else "1440"
            req["min_width"], req["min_height"] = RES_PRESETS[key]
            req["resolution_label"] = m.group(1).upper()
    return _video_req_shape(req)


def normalize_video_reqs(value):
    """规范化 planner-manifest 中显式登记的视频参数。"""
    if not isinstance(value, dict):
        return None
    req = {"container": [], "max_duration_sec": None, "min_duration_sec": None,
           "max_size_mb": None, "min_width": None, "min_height": None,
           "resolution_label": None, "notes": [], "source": "explicit"}
    cont = value.get("container", value.get("containers", value.get("format")))
    if isinstance(cont, str):
        cont = [cont]
    if isinstance(cont, (list, tuple)):
        req["container"] = sorted({str(x).strip().lower().lstrip(".") for x in cont if str(x).strip()})
    dur = value.get("max_duration_sec", value.get("max_duration_seconds"))
    if dur is None and value.get("max_duration_minutes") is not None:
        dur = float(value["max_duration_minutes"]) * 60.0
    if dur is not None:
        req["max_duration_sec"] = _as_num(dur)
    mindur = value.get("min_duration_sec", value.get("min_duration_seconds"))
    if mindur is None and value.get("min_duration_minutes") is not None:
        mindur = float(value["min_duration_minutes"]) * 60.0
    if mindur is not None:
        req["min_duration_sec"] = _as_num(mindur)
    size = value.get("max_size_mb", value.get("max_size_m"))
    if size is None and value.get("max_size_gb") is not None:
        size = float(value["max_size_gb"]) * 1024.0
    if size is not None:
        req["max_size_mb"] = _as_num(size)
    if value.get("min_width") is not None:
        req["min_width"] = int(_as_num(value["min_width"]) or 0)
    if value.get("min_height") is not None:
        req["min_height"] = int(_as_num(value["min_height"]) or 0)
    res = value.get("resolution") or value.get("min_resolution")
    if res and req["min_width"] is None:
        parsed = parse_video_requirements(str(res))
        req["min_width"], req["min_height"] = parsed["min_width"], parsed["min_height"]
        req["resolution_label"] = parsed["resolution_label"]
    if req["min_width"] is not None and req["min_height"] is not None and not req["resolution_label"]:
        preset = next((k for k, (w, h) in RES_PRESETS.items()
                       if w == req["min_width"] and h == req["min_height"]), None)
        req["resolution_label"] = f"{preset}P" if preset else f"{req['min_width']}x{req['min_height']}"
    req["notes"].extend([str(x) for x in (value.get("notes") or [])])
    return _video_req_shape(req)


def merge_video_reqs(explicit, parsed):
    """显式登记优先，未登记项回落到通知文本解析；两者都没有则保持未明确。"""
    if not explicit:
        return parsed
    out = dict(parsed or {})
    for k in ("container", "max_duration_sec", "min_duration_sec", "max_size_mb",
              "min_width", "min_height", "resolution_label"):
        v = explicit.get(k)
        if v not in (None, [], ""):
            out[k] = v
    out["notes"] = sorted(set((parsed or {}).get("notes", []) + explicit.get("notes", [])))
    out["source"] = "explicit+notice-text" if parsed and parsed.get("specified") and any(parsed["specified"].values()) else "explicit"
    return _video_req_shape(out)


def _evidence_quotes(planner_manifest, material_id):
    """把 planner-manifest 中该材料的证据引文附到清单项，供视频参数解析。"""
    if not planner_manifest or not material_id:
        return []
    me = (planner_manifest.get("materials_evidence") or {}).get(material_id) or {}
    refs = me.get("evidence_refs") or []
    by_id = {e.get("evidence_id"): e for e in (planner_manifest.get("evidence") or [])}
    out = []
    for ref in refs:
        e = by_id.get(ref)
        if e and (e.get("quote") or "").strip():
            out.append(f"[{e.get('locator', '')}] {e.get('quote', '')}".strip())
    return out


def _explicit_map(planner_manifest, types_file):
    """收集显式材料字段；--material-types 覆盖 planner-manifest。"""
    out = {}

    def put(mid, d):
        if not mid:
            return
        keep = {k: d.get(k) for k in ("is_file_material", "allowed_formats", "allowed_exts",
                                      "format_basis", "name", "type_note",
                                      "video_requirements", "video_requirement_text",
                                      "video_requirement_basis") if d.get(k) is not None}
        if keep:
            out.setdefault(str(mid), {}).update(keep)

    def absorb(container, default_source):
        if not container:
            return
        if isinstance(container, list):
            for x in container:
                if isinstance(x, dict):
                    put(x.get("material_id") or x.get("id"), x)
        elif isinstance(container, dict):
            for k, x in container.items():
                if isinstance(x, dict):
                    d = dict(x)
                    d.setdefault("material_id", k)
                    put(k, d)

    if planner_manifest:
        absorb(planner_manifest.get("materials"), "planner")
        me = planner_manifest.get("materials_evidence")
        if isinstance(me, dict):
            for k, x in me.items():
                if isinstance(x, dict):
                    put(k, x)
    if types_file:
        absorb(types_file.get("materials"), "types")
    return out


def _finalize_item(it, exp):
    """把显式类型/允许格式落到单项；缺失时保守推断。"""
    exp = exp or {}
    t = norm_type(exp.get("is_file_material"))
    if t is not None:
        src = "explicit-material-types" if exp.get("_from_types") else "explicit-planner-manifest"
    else:
        t, src = infer_is_file(it["name"], it["format_requirement"])
    it["is_file_material"] = t
    it["is_file_material_source"] = src

    af = exp.get("allowed_formats")
    if af is None and exp.get("allowed_exts") is not None:
        af = exp["allowed_exts"]
    parsed = parse_formats(af) if af is not None else parse_formats(it["format_requirement"])
    if parsed:
        it["allowed_exts"] = parsed["exts"]
        it["allowed_group"] = parsed["group"]
        it["allowed_any"] = parsed["any"]
        it["allowed_formats"] = parsed["tokens"]
        it["format_basis"] = "explicit" if af is not None else "format-text"
    else:
        it["allowed_exts"] = []
        it["allowed_group"] = None
        it["allowed_any"] = True
        it["allowed_formats"] = ["any"]
        it["format_basis"] = "explicit" if af is not None else "unspecified"
    it["format_basis_note"] = str(exp.get("format_basis") or "")
    it["type_note"] = str(exp.get("type_note") or "")
    it["file_expected"] = (t == "yes")          # 兼容旧字段
    # v0.3.0：视频参数要求 = 显式登记 > 通知文本（格式列 + 材料证据引文）
    text_parts = [it.get("format_requirement") or ""]
    text_parts += list(it.get("evidence_quotes") or [])
    if exp.get("video_requirement_text"):
        text_parts.append(str(exp["video_requirement_text"]))
    it["video_requirement_text"] = " ".join(x for x in text_parts if x).strip()
    parsed_v = parse_video_requirements(it["video_requirement_text"])
    explicit_v = normalize_video_reqs(exp.get("video_requirements"))
    it["video_requirements"] = merge_video_reqs(explicit_v, parsed_v)
    it["video_requirement_basis"] = str(exp.get("video_requirement_basis") or
                                        ("planner-manifest.video_requirements" if explicit_v else
                                         ("通知文本解析" if any(parsed_v.get("specified", {}).values()) else "")))
    return it


def manifest_from_xlsx(xlsx, sheet="材料清单", planner_manifest=None, types_file=None):
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, data_only=True)
    if sheet not in wb.sheetnames:
        cand = [s for s in wb.sheetnames if "材料" in s]
        if not cand:
            raise ValueError(f"无材料清单工作表: {wb.sheetnames}")
        sheet = cand[0]
    ws = wb[sheet]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(h).strip() if h else "" for h in rows[0]]

    def col(*names):
        for n in names:
            for i, h in enumerate(hdr):
                if n in h:
                    return i
        return None

    ci = {"id": col("材料编号", "编号"), "name": col("材料名称", "名称"), "applies": col("适用赛道", "适用"),
          "fmt": col("格式要求", "格式"), "evidence": col("来源依据", "证据"), "owner": col("负责人", "责任"),
          "due": col("截止日期", "截止"), "status": col("状态")}
    if ci["id"] is None or ci["name"] is None:
        raise ValueError(f"表头缺编号/名称列: {hdr}")
    explicit = _explicit_map(planner_manifest, types_file)
    types_ids = set()
    if types_file and isinstance(types_file.get("materials"), (dict, list)):
        mm = types_file["materials"]
        types_ids = set(mm.keys()) if isinstance(mm, dict) else {x.get("material_id") for x in mm}
    items = []
    for r in rows[1:]:
        if not r or r[ci["id"]] in (None, ""):
            continue
        due, prec = dnorm(r[ci["due"]] if ci["due"] is not None else None)
        mid = str(r[ci["id"]]).strip()
        exp = dict(explicit.get(mid, {}))
        exp["_from_types"] = mid in types_ids
        it = {"material_id": mid,
              "name": str(r[ci["name"]]).strip(),
              "applies": str(r[ci["applies"]] or "").strip() if ci["applies"] is not None else "",
              "format_requirement": str(r[ci["fmt"]] or "").strip() if ci["fmt"] is not None else "",
              "evidence_text": str(r[ci["evidence"]] or "").strip() if ci["evidence"] is not None else "",
              "owner": str(r[ci["owner"]] or "").strip() if ci["owner"] is not None else "",
              "deadline": due.isoformat() if due else None,
              "deadline_precision": prec if due else "missing→待确认",
              "status_user": str(r[ci["status"]] or "").strip() if ci["status"] is not None else "",
              "evidence_quotes": _evidence_quotes(planner_manifest, mid),
              "issues": []}
        items.append(_finalize_item(it, exp))
    return sheet, items

def _clean_name(nm):
    return re.sub(r"[《》〈〉「」『』【】\[\]（）()\"'“”‘’]", " ", nm or "")


def specific_tokens(m):
    """从材料名提取具体词（≥2字实义片段），泛词不计。"""
    nm = m["name"]
    toks = set()
    for seg in re.split(r"[（()/、，,\s]+", _clean_name(nm)):
        seg = seg.strip()
        if len(seg) >= 2 and seg not in ("版", "终稿") and seg.lower() not in GENERIC_TOKENS:
            toks.add(seg)
    for anchor in ("实验论文", "实验视频", "支撑材料", "评审版", "缴纳凭证", "报名表", "原创性", "承诺书",
                   "说明书", "开发文件", "演示视频", "附件包", "设计书"):
        if anchor in nm:
            toks.add(anchor)
    toks -= {t for t in toks if t.lower() in GENERIC_TOKENS}   # 泛词不得单独确证归属
    toks -= BROAD_TOKENS                                      # 通用词不得单独确证归属
    return {t for t in toks if t}


def broad_tokens(m):
    """材料名中的通用词，只用于产生“待人工确认”候选。"""
    nm = m["name"]
    toks = set()
    for seg in re.split(r"[（()/、，,\s]+", _clean_name(nm)):
        seg = seg.strip()
        if seg in BROAD_TOKENS:
            toks.add(seg)
    for t in BROAD_TOKENS:
        if t in nm:
            toks.add(t)
    return toks


def _allow(m):
    return set(m.get("allowed_exts") or []), m.get("allowed_group"), bool(m.get("allowed_any"))


def _allow_label(m):
    exts, grp, any_flag = _allow(m)
    if exts:
        return "/".join(sorted(exts))
    if grp:
        return f"{grp}(组)"
    return "任意(通知未规定)"


def _accept(m, f):
    m["files"].append({k: f[k] for k in ("path", "name", "ext", "size", "sha256", "group")})
    f["_used"] = True


def match_files(materials, mdir):
    files = []
    if mdir and Path(mdir).is_dir():
        for fp in sorted(Path(mdir).rglob("*")):
            if fp.is_file() and fp.name.lower() not in ("thumbs.db", ".ds_store"):
                ext = fp.suffix.lower()
                files.append({"path": str(fp), "name": fp.name, "ext": ext, "size": fp.stat().st_size,
                              "sha256": sha(fp),
                              "group": next((g for g, sg in EXT_GROUPS.items() if ext in sg), None),
                              "_used": False})
    applied = []
    for m in materials:
        m["files"] = []
        m["near_miss"] = []
        m["generic_candidates"] = []
        m["ambiguous_candidates"] = []
        m["empty_candidates"] = []
        if m.get("is_file_material") != "yes":
            continue
        sp_toks = specific_tokens(m)
        broad = broad_tokens(m)
        m["_weak"] = {g for g in WEAK_FOR_MATERIAL if g in m["name"]}
        exts, grp, any_flag = _allow(m)
        m["allowed_label"] = _allow_label(m)
        for f in files:
            nme = f["name"].lower()
            spec_hit = any(t.lower() in nme for t in sp_toks)
            broad_hit = any(g in nme for g in broad)
            weak = m.get("_weak", set())
            gen_hit = bool(weak) and any(g in nme for g in weak) and not spec_hit
            if spec_hit and f["size"] == 0:
                m["empty_candidates"].append(
                    {"name": f["name"], "ext": f["ext"], "size": 0, "sha256": f["sha256"][:16],
                     "why": "0 字节文件，不能判定已提交"})
                continue
            if spec_hit:
                if exts:
                    if f["ext"] in exts:
                        _accept(m, f)
                    else:
                        m["near_miss"].append({"name": f["name"], "ext": f["ext"], "group": f["group"],
                                               "expected": _allow_label(m), "sha256": f["sha256"][:16],
                                               "reason": "ext_not_allowed"})
                elif grp:
                    if f["group"] == grp:
                        _accept(m, f)
                    else:
                        m["near_miss"].append({"name": f["name"], "ext": f["ext"], "group": f["group"],
                                               "expected": _allow_label(m), "sha256": f["sha256"][:16],
                                               "reason": "group_mismatch"})
                else:
                    _accept(m, f)
            elif broad_hit or gen_hit:
                m["generic_candidates"].append(
                    {"name": f["name"], "ext": f["ext"], "group": f["group"], "sha256": f["sha256"][:16],
                     "why": "仅命中通用词/弱词，归属待人工确认"})
            elif (exts and f["ext"] in exts) or (grp and f["group"] == grp):
                # 仅扩展相符：文件侧提示，不挂材料（保持“宁可待确认不误报”）
                f.setdefault("ext_hints", []).append(m["material_id"])
        applied.append(m)
    # 同一文件被多项材料命中：全部转人工确认，不得各自记 submitted
    claims = {}
    for m in applied:
        for f in m["files"]:
            claims.setdefault(f["name"], []).append(m["material_id"])
    for m in applied:
        keep = []
        for f in m["files"]:
            owners = sorted(set(claims.get(f["name"], [])))
            if len(owners) > 1:
                m["ambiguous_candidates"].append(
                    {"name": f["name"], "ext": f["ext"], "group": f["group"], "sha256": f["sha256"][:16],
                     "materials": owners, "why": "同一文件命中多项材料，归属待人工确认"})
            else:
                keep.append(f)
        m["files"] = keep
    touched = set()
    for m in applied:
        for f in m["files"]:
            touched.add(f["name"])
        for f in m["near_miss"]:
            touched.add(f["name"])
        for f in m["ambiguous_candidates"]:
            touched.add(f["name"])
        for f in m["empty_candidates"]:
            touched.add(f["name"])
    unmatched = [{"name": f["name"], "ext_group": f["group"],
                  "ext_hint_materials": f.get("ext_hints", []),
                  "weak_candidate_of": [m["material_id"] for m in applied
                                        if any(c["name"] == f["name"] for c in m.get("generic_candidates", []))]}
                 for f in files if f["name"] not in touched]
    for m in applied:
        m.pop("_weak", None)
    return applied, unmatched


def find_ffprobe(explicit=None):
    """定位 ffprobe：--ffprobe > ZST_FFPROBE > PATH。返回 (path|None, reason)。"""
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return str(p), ""
        return None, f"指定的 ffprobe 不存在：{explicit}"
    env = os.environ.get("ZST_FFPROBE")
    if env:
        if Path(env).is_file():
            return env, ""
        return None, f"ZST_FFPROBE 指向的文件不存在：{env}"
    p = shutil.which("ffprobe")
    if p:
        return p, ""
    return None, "未找到 ffprobe（可安装 ffmpeg，或用 --ffprobe / 环境变量 ZST_FFPROBE 指定）"


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def probe_video(path, ffprobe):
    """调用 ffprobe 读取视频；失败返回 (None, 原因)。"""
    cmd = [ffprobe, "-v", "error", "-print_format", "json", "-show_format",
           "-show_streams", "-select_streams", "v:0", str(path)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return None, "ffprobe 不可执行"
    except subprocess.TimeoutExpired:
        return None, "ffprobe 读取超时（30s）"
    if p.returncode != 0:
        err = (p.stderr or p.stdout or "").strip().splitlines()
        return None, "ffprobe 无法解析：" + (err[-1][:160] if err else f"exit {p.returncode}")
    try:
        data = json.loads(p.stdout)
    except Exception:
        return None, "ffprobe 输出不是有效 JSON"
    streams = data.get("streams") or []
    if not streams:
        return None, "未找到视频流（可能不是视频文件）"
    v = streams[0]
    fmt = data.get("format") or {}
    width, height = int(v.get("width") or 0), int(v.get("height") or 0)
    if width <= 0 or height <= 0:
        return None, "视频流缺少有效宽高"
    rot = 0
    for sd in (v.get("side_data_list") or []):
        if sd.get("rotation") is not None:
            rot = int(_float(sd.get("rotation")) or 0)
    if not rot:
        rot = int(_float((v.get("tags") or {}).get("rotate")) or 0)
    if abs(rot) % 180 == 90:
        width, height = height, width
    duration = _float(fmt.get("duration")) or _float(v.get("duration")) or 0.0
    fsize = _float(fmt.get("size"))
    size = int(fsize) if fsize and fsize > 0 else os.path.getsize(path)
    tags = fmt.get("tags") or {}
    return {"width": width, "height": height, "duration_sec": duration,
            "size_bytes": size, "size_mb": size / (1024.0 * 1024.0),
            "size_source": "ffprobe" if fsize and fsize > 0 else "os.stat",
            "format_name": fmt.get("format_name") or "",
            "format_long_name": fmt.get("format_long_name") or "",
            "major_brand": str(tags.get("major_brand") or "").strip(),
            "compatible_brands": str(tags.get("compatible_brands") or "").strip(),
            "codec": v.get("codec_name") or "",
            "bit_rate": _float(fmt.get("bit_rate")) or _float(v.get("bit_rate")),
            "rotation": rot}, ""


def _is_video_material(m):
    exts = {str(x).lower() for x in (m.get("allowed_exts") or [])}
    if exts & VIDEO_EXTS:
        return True
    if m.get("allowed_group") == "video":
        return True
    return bool(re.search(r"视频|video", m.get("name") or "", re.I))


def _res_ok(w, h, rw, rh):
    """方向不敏感：短边≥要求短边且长边≥要求长边。"""
    return min(w, h) >= min(rw, rh) and max(w, h) >= max(rw, rh)


def _dur_label(req):
    if req.get("duration_rule_pending"):
        return f"{req.get('duration_rule_text') or ''}（下限>上限，待确认）"
    mn, mx = req.get("min_duration_sec"), req.get("max_duration_sec")
    if mn is not None and mx is not None:
        return (f"{_fmt_sec(mn)}–{_fmt_sec(mx)}s"
                f"（{mn/60:.4g}–{mx/60:.4g}分钟）")
    if mx is not None:
        return f"≤{_fmt_sec(mx)}s" + (f"（{mx/60:.4g}分钟）" if mx >= 60 else "")
    if mn is not None:
        return f"≥{_fmt_sec(mn)}s" + (f"（{mn/60:.4g}分钟）" if mn >= 60 else "")
    return "通知未明确"


def _req_label(req):
    parts = []
    if req.get("container"):
        parts.append("/".join(x.upper() for x in req["container"]))
    mn, mx = req.get("min_duration_sec"), req.get("max_duration_sec")
    if req.get("duration_rule_pending"):
        parts.append(f"{req.get('duration_rule_text') or ''}（下限>上限，待确认）")
    elif mn is not None and mx is not None:
        parts.append(f"{_fmt_sec(mn)}–{_fmt_sec(mx)}s"
                     f"（{mn/60:.4g}–{mx/60:.4g}分钟）")
    elif mx is not None:
        parts.append(f"≤{_fmt_sec(mx)}s" + (f"（{mx/60:.4g}分钟）" if mx >= 60 else ""))
    elif mn is not None:
        parts.append(f"≥{_fmt_sec(mn)}s" + (f"（{mn/60:.4g}分钟）" if mn >= 60 else ""))
    if req.get("max_size_mb") is not None:
        parts.append(f"≤{req['max_size_mb']:.0f}MB")
    if req.get("min_width") and req.get("min_height"):
        parts.append(f"≥{req['min_width']}×{req['min_height']}" +
                     (f"（{req['resolution_label']}）" if req.get("resolution_label") else ""))
    return "；".join(parts) if parts else "未明确"


def _measured_label(pr):
    if not pr:
        return "—"
    fn = (pr.get("format_name") or "").lower()
    major = (pr.get("major_brand") or "").strip().lower()
    fmt = "mov" if major.startswith("qt") else ("mp4" if "mp4" in fn else ((fn.split(",")[0] or "—")))
    return (f"{pr['width']}×{pr['height']}；{pr['duration_sec']:.1f}s；"
            f"{pr['size_mb']:.2f}MB；{fmt}/{pr.get('codec') or '—'}")


def _manual_review(text):
    out = []
    for label, pat in MANUAL_REVIEW_PATTERNS:
        if pat.search(text or ""):
            if label == "匿名":
                out.append("匿名：需人工复核画面/字幕/口播是否出现姓名、院系、单位等身份信息")
            else:
                out.append("签章：需人工复核签字/盖章页（本工具不做签章识别）")
    return out


def _video_suggestion(failed, req):
    parts = []
    for c in failed:
        if c["key"] == "resolution":
            parts.append(f"重新导出为 {req.get('min_width')}×{req.get('min_height')} 及以上（当前 {c['measured']}）")
        elif c["key"] == "duration":
            mn, mx = req.get("min_duration_sec"), req.get("max_duration_sec")
            if mn is not None and mx is not None:
                parts.append(f"调整到 {_fmt_sec(mn)}–{_fmt_sec(mx)} 秒之间（当前 {c['measured']}）")
            elif mn is not None:
                parts.append(f"延长到 {_fmt_sec(mn)} 秒以上（当前 {c['measured']}）")
            elif mx is not None:
                parts.append(f"剪辑到 {_fmt_sec(mx)} 秒以内（当前 {c['measured']}）")
            else:
                parts.append(f"调整时长（当前 {c['measured']}）")
        elif c["key"] == "size":
            parts.append(f"压缩到 {req.get('max_size_mb', 0):.0f} MB 以内（当前 {c['measured']}）")
        elif c["key"] == "container":
            parts.append(f"改用 {('/'.join(x.upper() for x in req.get('container') or ['MP4']))} 封装（当前 {c['measured']}）")
    return "；".join(parts)


def _check_one_video(f, m, req, ffprobe):
    """检查单个视频文件；返回逐项检查与结论。"""
    out = {"name": f["name"], "path": f["path"], "sha256": f.get("sha256", ""),
           "status": "pending", "reason": "", "suggestion": "", "checks": [],
           "measured": None, "probe_error": ""}
    pr, err = probe_video(f["path"], ffprobe) if ffprobe else (None, "未找到 ffprobe")
    if not pr:
        out["probe_error"] = err
        out["reason"] = err
        out["suggestion"] = ("安装 ffmpeg/ffprobe 或使用 --ffprobe 指定可执行文件后复检"
                             if (err.startswith("未找到 ffprobe") or "不可执行" in err) else
                             "确认文件可正常播放；如为占位/损坏文件，请重新导出后复检")
        # 参数无法读取时仍把已登记要求列出，便于用户对照
        for key, label, required in (
            ("container", "封装格式", "/".join(x.upper() for x in (req.get("container") or [])) or "通知未明确"),
            ("duration", "时长", _dur_label(req)),
            ("size", "文件大小", f"≤{req['max_size_mb']:.0f}MB" if req.get("max_size_mb") is not None else "通知未明确"),
            ("resolution", "分辨率", f"≥{req['min_width']}×{req['min_height']}" if req.get("min_width") else "通知未明确"),
        ):
            out["checks"].append({"key": key, "label": label, "specified": bool(req.get("specified", {}).get(key)),
                                  "required": required, "measured": "无法读取", "ok": None})
        return out
    out["measured"] = pr
    checks = []
    # 封装
    cont_req = req.get("container") or (["mp4"] if ".mp4" in {str(x).lower() for x in (m.get("allowed_exts") or [])} else [])
    fmt_name = (pr.get("format_name") or "").lower()
    major = (pr.get("major_brand") or "").strip().lower()
    long_name = (pr.get("format_long_name") or "").lower()
    # QuickTime/MOV 与 MP4 共用 mov,mp4,... 的 format_name；必须看 major_brand，
    # 否则“MOV 改后缀为 .mp4”会被误判为 MP4 通过。
    is_quicktime = (major.startswith("qt") if major
                    else ("quicktime" in long_name and "mp4" not in long_name))
    actual_fmt = ("mov" if is_quicktime else
                  ("mp4" if "mp4" in fmt_name else (fmt_name.split(",")[0] or f.get("ext").lstrip(".")))).lower()
    cont_ok = True
    if cont_req:
        for x in cont_req:
            if x == "mp4":
                cont_ok = cont_ok and ("mp4" in fmt_name) and not is_quicktime
            else:
                cont_ok = cont_ok and (x == actual_fmt or x in fmt_name)
    checks.append({"key": "container", "label": "封装格式", "specified": bool(cont_req),
                   "required": "/".join(x.upper() for x in cont_req) if cont_req else "通知未明确",
                   "measured": actual_fmt or f.get("ext", ""), "ok": cont_ok if cont_req else None,
                   "reason": "" if cont_req else "通知未明确封装格式要求"})
    # 时长：支持上限、下限；容差仅 0.05s，避免 1.7s 上限被 2.0s 蒙混通过
    max_d = req.get("max_duration_sec")
    min_d = req.get("min_duration_sec")
    dur = pr.get("duration_sec") or 0.0
    rule_pending = bool(req.get("duration_rule_pending"))
    dur_specified = rule_pending or (max_d is not None or min_d is not None)
    dur_reason = ""
    if rule_pending:
        dur_req = f"{req.get('duration_rule_text') or ''}（下限>上限，待确认）"
        dur_ok = None
        dur_reason = "时长区间换算后下限大于上限，规则待确认"
    elif max_d is not None and min_d is not None:
        dur_req = f"{_fmt_sec(min_d)}–{_fmt_sec(max_d)}s"
        dur_ok = (min_d - 0.05) <= dur <= (max_d + 0.05) if dur > 0 else None
    elif max_d is not None:
        dur_req = f"≤{_fmt_sec(max_d)}s"
        dur_ok = (dur <= max_d + 0.05) if dur > 0 else None
    elif min_d is not None:
        dur_req = f"≥{_fmt_sec(min_d)}s"
        dur_ok = (dur >= min_d - 0.05) if dur > 0 else None
    else:
        dur_req = "通知未明确"
        dur_ok = None
        dur_reason = "通知未明确时长要求"
    if dur_specified and dur <= 0 and not rule_pending:
        dur_reason = "ffprobe 未返回有效时长"
    checks.append({"key": "duration", "label": "时长", "specified": dur_specified,
                   "required": dur_req,
                   "measured": f"{dur:.1f}s" if dur > 0 else "无法读取",
                   "ok": dur_ok, "reason": dur_reason})
    # 大小
    max_s = req.get("max_size_mb")
    size_ok = (pr["size_bytes"] <= max_s * 1024 * 1024) if max_s is not None else None
    checks.append({"key": "size", "label": "文件大小", "specified": max_s is not None,
                   "required": f"≤{max_s:.0f}MB" if max_s is not None else "通知未明确",
                   "measured": f"{pr['size_mb']:.2f}MB", "ok": size_ok,
                   "reason": "" if max_s is not None else "通知未明确文件大小要求"})
    # 分辨率
    rw, rh = req.get("min_width"), req.get("min_height")
    res_ok = _res_ok(pr["width"], pr["height"], rw, rh) if rw and rh else None
    checks.append({"key": "resolution", "label": "分辨率", "specified": bool(rw and rh),
                   "required": f"≥{rw}×{rh}" + (f"（{req.get('resolution_label')}）" if req.get("resolution_label") else "") if rw and rh else "通知未明确",
                   "measured": f"{pr['width']}×{pr['height']}", "ok": res_ok,
                   "reason": "" if rw and rh else "通知未明确分辨率要求"})
    out["checks"] = checks
    failed = [c for c in checks if c["specified"] and c["ok"] is False]
    unresolved = [c for c in checks if c["specified"] and c["ok"] is None]
    unknown = [c for c in checks if not c["specified"]]
    if failed:
        out["status"] = "failed"
        out["reason"] = "；".join(f"{c['label']}不达标：{c['measured']}（要求 {c['required']}）" for c in failed)
        out["suggestion"] = _video_suggestion(failed, req)
    elif unresolved:
        out["status"] = "pending"
        out["reason"] = "参数无法判定：" + "、".join(f"{c['label']}（{c.get('reason') or '无法读取'}）" for c in unresolved)
        out["suggestion"] = "确认文件可正常播放且 ffprobe 能读出完整参数后复检"
    elif unknown:
        out["status"] = "pending"
        out["reason"] = "通知未明确：" + "、".join(c["label"] for c in unknown) + "；已明确项通过"
        out["suggestion"] = "向组委会确认未明确项，并在 planner-manifest.video_requirements 登记后复检"
    else:
        out["status"] = "passed"
        out["reason"] = "已明确参数全部通过"
    if req.get("notes"):
        out["reason"] += "；" + "；".join(req["notes"])
    return out


def check_video_materials(materials, ffprobe=None, ffprobe_error=None):
    """为视频类材料补充本地匹配与 ffprobe 参数检查（不改动原 status）。"""
    for m in materials:
        if m.get("is_file_material") != "yes" or not _is_video_material(m):
            continue
        files = m.get("files") or []
        m["local_match"] = "本地已匹配" if files else "未匹配"
        req = m.get("video_requirements")
        if not req or not any((req.get("specified") or {}).values()):
            req = parse_video_requirements(m.get("video_requirement_text") or m.get("format_requirement") or "")
        m["video_requirements"] = req
        vc = {"status": "not_applicable", "label": "不适用", "reason": "",
              "requirement_label": _req_label(req), "requirements": req,
              "requirement_source": req.get("source", ""),
              "requirement_text": m.get("video_requirement_text") or "",
              "files": [], "manual_review": _manual_review(m.get("video_requirement_text") or "")}
        if not files:
            vc["reason"] = ("文件名命中但扩展名不符，未进入参数检查（见材料状态）"
                            if m.get("near_miss") else "未找到匹配文件（见材料状态）")
            m["video_check"] = vc
            continue
        if not ffprobe:
            vc.update({"status": "pending", "label": "视频参数待确认",
                       "reason": ffprobe_error or "未找到 ffprobe，无法读取视频参数",
                       "suggestion": "安装 ffmpeg/ffprobe，或用 --ffprobe / 环境变量 ZST_FFPROBE 指定路径后复检"})
            m["video_check"] = vc
            continue
        results = [_check_one_video(f, m, req, ffprobe) for f in files]
        vc["files"] = results
        failed = [r for r in results if r["status"] == "failed"]
        pending = [r for r in results if r["status"] == "pending"]
        if failed:
            vc.update({"status": "failed", "label": "视频参数不通过", "reason": failed[0]["reason"],
                       "suggestion": failed[0]["suggestion"], "measured": failed[0]["measured"],
                       "checks": failed[0]["checks"]})
        elif pending:
            vc.update({"status": "pending", "label": "视频参数待确认", "reason": pending[0]["reason"],
                       "suggestion": pending[0]["suggestion"], "measured": pending[0]["measured"],
                       "checks": pending[0]["checks"]})
        else:
            vc.update({"status": "passed", "label": "视频参数通过", "reason": "已明确参数全部通过",
                       "suggestion": "", "measured": results[0]["measured"], "checks": results[0]["checks"]})
        m["video_check"] = vc


def check(manifest_items, mdir, task_refs=None, ffprobe=None, ffprobe_error=None):
    for m in manifest_items:
        refs = (task_refs or {}).get(m["material_id"], [])
        m["task_refs"] = refs
        m["task_refs_note"] = "keyword近似映射，待用户确认" if refs else ""
        t = m.get("is_file_material", "unknown")
        if t == "no":
            m["status"] = "process_item(线上办理/非文件项)"
        elif t == "unknown":
            m["status"] = "confirm_pending(材料类型未判定)"
            m["issues"].append("清单未给显式 is_file_material，名称/格式不足以判定是否文件项 → 待人工确认")
            m.setdefault("files", [])
            m.setdefault("near_miss", [])
        elif mdir is None:
            m["status"] = "pending_submission"
            m.setdefault("files", [])
            m.setdefault("near_miss", [])
        elif m["files"]:
            m["status"] = "submitted"
            if m["near_miss"]:
                m["issues"].append(f"另有 {len(m['near_miss'])} 个具体词命中但格式不符的文件（待人工确认是否另一版本）")
            if m.get("ambiguous_candidates"):
                m["issues"].append(f"另有 {len(m['ambiguous_candidates'])} 个文件同时命中多项材料（待人工确认归属）")
            if m.get("empty_candidates"):
                m["issues"].append(f"另有 {len(m['empty_candidates'])} 个 0 字节文件（不能判定已提交）")
        elif m["near_miss"]:
            m["status"] = "format_mismatch_pending"
            exp = m["near_miss"][0].get("expected") or _allow_label(m)
            m["issues"].append(f"具体词命中但扩展名不符（允许：{exp}）：按待确认处理，不记 submitted")
        elif m.get("ambiguous_candidates"):
            m["status"] = "generic_match_pending"
            m["issues"].append("同一文件命中多项材料，归属待人工确认；不记 submitted")
        elif m.get("empty_candidates"):
            m["status"] = "generic_match_pending"
            m["issues"].append("仅命中 0 字节文件，不能判定已提交；待人工确认")
        elif m["generic_candidates"]:
            m["status"] = "generic_match_pending"
            m["issues"].append("仅命中通用词/弱词或扩展名（如 作品报名说明.pdf）：不自动标记已提交；待人工确认归属")
        else:
            m["status"] = "missing"
    # v0.3.0：仅在提供材料目录时读取实际文件做视频参数检查；不改动原 status
    if mdir is not None:
        check_video_materials(manifest_items, ffprobe, ffprobe_error)
    summary = {
        "submitted": [m["material_id"] for m in manifest_items if m["status"] == "submitted"],
        "missing": [m["material_id"] for m in manifest_items if m["status"] == "missing"],
        "format_mismatch_pending": [m["material_id"] for m in manifest_items if m["status"].startswith("format_mismatch")],
        "generic_match_pending": [m["material_id"] for m in manifest_items if m["status"] == "generic_match_pending"],
        "pending_submission": [m["material_id"] for m in manifest_items if m["status"] == "pending_submission"],
        "process_items": [m["material_id"] for m in manifest_items if m["status"].startswith("process_item")],
        "type_unknown": [m["material_id"] for m in manifest_items if m.get("is_file_material") == "unknown"],
    }
    summary["missing_effective"] = sorted(set(summary["missing"]) | set(summary["format_mismatch_pending"])
                                          | set(summary["generic_match_pending"]))
    summary["confirm_pending"] = sorted(set(summary["type_unknown"]) | set(summary["format_mismatch_pending"])
                                        | set(summary["generic_match_pending"]))
    video_items = [m for m in manifest_items if m.get("video_check")]
    summary["video_passed"] = sorted(m["material_id"] for m in video_items
                                     if m["video_check"]["status"] == "passed")
    summary["video_failed"] = sorted(m["material_id"] for m in video_items
                                     if m["video_check"]["status"] == "failed")
    summary["video_pending"] = sorted(m["material_id"] for m in video_items
                                      if m["video_check"]["status"] == "pending")
    summary["video_not_applicable"] = sorted(m["material_id"] for m in video_items
                                             if m["video_check"]["status"] == "not_applicable")
    summary["video_attention"] = sorted(set(summary["video_failed"]) | set(summary["video_pending"]))
    # 视频实测不通过=已确认不达标，必须进入有效缺失/待处理，不能只看 submitted
    summary["missing_effective"] = sorted(set(summary["missing_effective"]) | set(summary["video_failed"]))
    summary["action_required"] = sorted(set(summary["missing_effective"]) | set(summary["video_pending"]))
    summary["ambiguous_files"] = sorted({c["name"] for m in manifest_items
                                         for c in (m.get("ambiguous_candidates") or [])})
    summary["empty_files"] = sorted({c["name"] for m in manifest_items
                                     for c in (m.get("empty_candidates") or [])})
    return manifest_items, summary


def report(res, summary, as_of, mdir, rehearsal=False, simulated=None, mode=None):
    lines = []
    simulated = bool(rehearsal) if simulated is None else bool(simulated)
    mode = mode or ("rehearsal" if rehearsal else ("simulation" if simulated else "formal"))
    if mode == "rehearsal":
        lines.append("> ⚠ 演练模式（模拟数据）：本报告仅用于流程演示，不得作为正式参赛结论。")
    elif simulated:
        lines.append("> ⚠ 模拟模式（isolation=simulation，模拟数据）：本报告不得作为正式参赛结论。")
    lines += [f"# 材料检查结果（material-compliance v{VERSION}｜as_of {as_of}｜材料目录："
              + (mdir if mdir else "未提供 → 输出待提交清单") + "）",
              "", "| 编号 | 材料 | 类型 | 状态 | 本地匹配 | 视频参数 | 允许格式 | 截止 | 负责人 | 证据(来源+定位) | 文件/初检问题 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    n_sub = n_mis = n_fmt = n_proc = n_conf = 0
    for m in res:
        ev = (m["evidence_text"][:40] + "…") if len(m["evidence_text"]) > 40 else (m["evidence_text"]
              or "待确认（缺定位）")
        t = m.get("is_file_material", "unknown")
        if t == "no":
            n_proc += 1
        elif t == "unknown":
            n_conf += 1
        elif m["status"] == "submitted":
            n_sub += 1
        elif m["status"] == "missing":
            n_mis += 1
        elif m["status"].startswith("format_mismatch"):
            n_fmt += 1
        fs = ("；".join(f["name"] for f in m.get("files", [])) or "—")
        nm = m.get("near_miss", [])
        if nm:
            fs += "｜近似命中待人工确认:" + ",".join(f"{x['name']}(≠{x.get('expected', '?')})" for x in nm[:2])
        if m["issues"]:
            fs += "｜" + "；".join(m["issues"])[:70]
        vc = m.get("video_check") or {}
        lm = m.get("local_match", "—") if t == "yes" else "—"
        vl = vc.get("label", "—") if vc else "—"
        lines.append(f"| {m['material_id']} | {m['name'][:16]} | {t} | {m['status']} | {lm} | {vl} | "
                     f"{_allow_label(m) if t == 'yes' else '—'} | "
                     f"{m['deadline'] or '待确认'}({m['deadline_precision']}) | {m['owner'] or '待确认'} | {ev} | {fs} |")
    # v0.3.0：视频参数单列，实测值/要求值/补件建议逐文件展示
    video_items = [m for m in res if m.get("video_check")]
    if video_items:
        lines += ["", "## 视频参数检查（ffprobe 实测）",
                  "| 编号 | 文件 | 本地匹配 | 参数结论 | 实测值 | 要求值 | 不通过项/原因 | 补件建议 |",
                  "|---|---|---|---|---|---|---|---|"]
        for m in video_items:
            vc = m["video_check"]
            rows = vc.get("files") or [None]
            for fr in rows:
                if fr:
                    label = {"passed": "视频参数通过", "failed": "视频参数不通过",
                             "pending": "视频参数待确认"}.get(fr.get("status"), "视频参数待确认")
                    fname = fr.get("name") or "—"
                    measured = _measured_label(fr.get("measured"))
                    reason = fr.get("reason") or "—"
                    suggestion = fr.get("suggestion") or "—"
                else:
                    label = vc.get("label", "视频参数待确认")
                    fname = "—"
                    measured = "—"
                    reason = vc.get("reason") or "—"
                    suggestion = vc.get("suggestion") or "—"
                lines.append(f"| {m['material_id']} | {fname} | {m.get('local_match', '—')} | {label} | "
                             f"{measured} | {vc.get('requirement_label', '未明确')} | {reason} | {suggestion} |")
            for note in vc.get("manual_review") or []:
                lines.append(f"- {m['material_id']} 人工复核：{note}")
    # 汇总行：由上方同一份 res/summary 逐类计数，禁止另算
    lines += ["", "## 汇总（与明细同源）",
              f"- 已提交 submitted：{n_sub} {sorted(summary['submitted'])}",
              f"- 缺失 missing：{n_mis} {summary['missing']}",
              f"- 格式不符待人工确认 format_mismatch：{n_fmt} {summary['format_mismatch_pending']}",
              f"- 泛词候选待确认 generic_match_pending：{len(summary['generic_match_pending'])} {summary['generic_match_pending']}",
              f"- 流程/线上项 process_item：{n_proc} {summary['process_items']}",
              f"- **待确认（类型/格式/归属未定）confirm_pending：{len(summary['confirm_pending'])} {summary['confirm_pending']}**",
              f"- 其中材料类型未判定 type_unknown：{len(summary['type_unknown'])} {summary['type_unknown']}",
              f"- 有效缺失（缺失+格式不符+泛词候选+视频不通过）missing_effective：{summary['missing_effective']}",
              f"- 待处理清单 action_required（有效缺失+视频待确认）：{summary.get('action_required', [])}"]
    if video_items:
        lines += [f"- 视频参数通过 video_passed：{len(summary.get('video_passed', []))} {summary.get('video_passed', [])}",
                  f"- 视频参数不通过 video_failed：{len(summary.get('video_failed', []))} {summary.get('video_failed', [])}",
                  f"- 视频参数待确认 video_pending：{len(summary.get('video_pending', []))} {summary.get('video_pending', [])}",
                  f"- 视频需关注（不通过+待确认）video_attention：{summary.get('video_attention', [])}"]
    if summary.get("ambiguous_files"):
        lines.append("- 同一文件命中多项材料（待人工确认）：" + "、".join(summary["ambiguous_files"]))
    if summary.get("empty_files"):
        lines.append("- 0 字节文件（不能判定已提交）：" + "、".join(summary["empty_files"]))
    lines.append("- 未归类文件：" + (", ".join(f"{u['name']}" + (f"(候选{','.join(u['ext_hint_materials'])}？)" if u.get("ext_hint_materials") else "") for u in summary.get("unmatched_files", [])) or "无"))
    if mdir is None:
        lines.append("- 本轮为待提交清单：逐项含依据与截止，补齐材料后重跑本命令即可复检。")
    lines.append("> 下一轮深查：内容格式细则、匿名信息、签字盖章；本轮不判定这些维度（视频匿名/签章仅提示人工复核）。")
    return "\n".join(lines)


def link_env(result_path, env_path, out_path):
    env = json.loads(Path(env_path).read_text(encoding="utf-8"))
    res = json.loads(Path(result_path).read_text(encoding="utf-8"))
    if env.get("project_id") != res.get("project_id"):
        print(json.dumps({"fatal": "JT-EID", "detail": [env.get("project_id"), res.get("project_id")]},
                         ensure_ascii=False))
        sys.exit(2)
    e_iso = normalize_isolation(env.get("isolation"), "env.isolation")
    r_iso = normalize_isolation(res.get("isolation"), "mc-result.isolation")
    if e_iso and r_iso and e_iso != r_iso and "unknown" not in (e_iso, r_iso):
        print(json.dumps({"fatal": "JT-ISO", "detail": [e_iso, r_iso]}, ensure_ascii=False))
        sys.exit(3)
    env["materials_schema"] = "zst-materials/1.1"
    env["materials"] = res["materials"]
    env["materials_summary"] = res["summary"]
    env.setdefault("changelog", []).append({
        "crl_rev": len(env.get("changelog", [])) + 1, "ts": datetime.now().isoformat(timespec="seconds"),
        "actor": f"material-compliance@{VERSION}", "op": "update", "entity": "project", "field": "materials",
        "old": None, "new": f"{len(res['materials'])} items", "rationale": "materials linked",
        "evidence_refs": [], "base_revision": env.get("revision", {}).get("project_rev"),
        "joint_conflict_ref": None, "prev_link": env["changelog"][-1]["chain_hash"] if env.get("changelog") else "GENESIS"})
    last = env["changelog"][-1]
    body = {k: v for k, v in last.items() if k != "chain_hash"}
    last["chain_hash"] = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()
    Path(out_path).write_text(json.dumps(env, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"linked": True, "into": str(out_path), "isolation_note": f"{e_iso}≈{r_iso}"}


VALID_ISOLATION = ("real", "simulation", "unknown")


def normalize_isolation(value, source="--isolation"):
    """统一隔离口径：去首尾空白 + 小写；空值视为 unknown，非空未知值直接输入错误。"""
    if value is None:
        return "unknown"
    s = str(value).strip().lower()
    if not s:
        return "unknown"
    if s not in VALID_ISOLATION:
        print(json.dumps({"fatal": "ISOLATION_INVALID",
                          "detail": {"source": source, "value": value,
                                     "allowed": list(VALID_ISOLATION)},
                          "hint": "isolation 只能是 real / simulation / unknown（忽略首尾空白与大小写）"},
                         ensure_ascii=False))
        sys.exit(2)
    return s


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8")) if path else None


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("manifest"); m.add_argument("--xlsx", required=True); m.add_argument("--sheet", default="材料清单")
    m.add_argument("--out"); m.add_argument("--project-id", default="unknown")
    m.add_argument("--isolation", default=None,
                   help="real|simulation|unknown；首尾空白忽略、大小写不敏感")
    m.add_argument("--planner-manifest")          # F-1: 读显式 is_file_material / allowed_formats
    m.add_argument("--material-types")            # F-1: 独立显式类型文件（优先级最高）
    m.add_argument("--rehearsal", action="store_true")   # v0.3.0: 演练模式标记
    c = sub.add_parser("check"); c.add_argument("--manifest", required=True); c.add_argument("--materials-dir")
    c.add_argument("--out-json"); c.add_argument("--out-md"); c.add_argument("--today")
    c.add_argument("--task-refs")  # json map
    c.add_argument("--ffprobe")    # v0.3.0: 视频参数检查（ffprobe 路径）
    c.add_argument("--rehearsal", action="store_true")
    l = sub.add_parser("link"); l.add_argument("--result", required=True); l.add_argument("--env", required=True)
    l.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.cmd == "manifest":
        sheet, items = manifest_from_xlsx(a.xlsx, a.sheet, _load_json(a.planner_manifest), _load_json(a.material_types))
        for it in items:  # sha of manifest itself
            it["manifest_row_hash"] = hashlib.sha256(json.dumps(it, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]
        iso = normalize_isolation(a.isolation, "--isolation")
        sim_manifest = iso == "simulation"
        simulated = bool(a.rehearsal or sim_manifest)
        mode = "rehearsal" if a.rehearsal else ("simulation" if simulated else "formal")
        out = {"standard": "zst-js/1.0.1/materials", "schema": "zst-materials/1.1",
               "checker_version": VERSION, "project_id": a.project_id, "isolation": iso,
               "mode": mode,
               "simulated": simulated,
               "source_sheet": sheet, "materials": items,
               "generated_at": datetime.now().isoformat(timespec="seconds")}
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        cnt = {k: sum(1 for i in items if i["is_file_material"] == k) for k in ("yes", "no", "unknown")}
        print(json.dumps({"mode": "manifest", "sheet": sheet, "materials": len(items),
                          "is_file_material": cnt,
                          "allowed_formats_explicit": sum(1 for i in items if i["format_basis"] == "explicit"),
                          "out": a.out}, ensure_ascii=False))
    elif a.cmd == "check":
        man = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
        today = date.fromisoformat(a.today) if a.today else date.today()
        items = man["materials"]
        if a.materials_dir is not None and not Path(a.materials_dir).is_dir():
            # F-3：显式传入不存在的目录 → 明确报路径并非零退出，不静默按空目录处理
            print(json.dumps({"fatal": "MATERIALS_DIR_NOT_FOUND", "path": str(Path(a.materials_dir)),
                              "hint": "材料目录不存在；如需待提交清单请省略 --materials-dir"},
                             ensure_ascii=False))
            sys.exit(5)
        unmatched = []
        if a.materials_dir is not None:
            _, unmatched = match_files(items, a.materials_dir)
        fp, ferr = find_ffprobe(a.ffprobe)
        res, summary = check(items, a.materials_dir,
                             json.loads(Path(a.task_refs).read_text(encoding="utf-8")) if a.task_refs else None,
                             fp, ferr)
        summary["ffprobe"] = {"path": fp, "error": ferr}
        summary["unmatched_files"] = unmatched
        summary["materials_dir_status"] = "not_provided" if a.materials_dir is None else "ok"
        summary["as_of"] = str(today)
        # deadline 过期初判
        for m_ in res:
            if m_["deadline"]:
                m_["deadline_passed"] = date.fromisoformat(m_["deadline"]) < today
        man_iso = normalize_isolation(man.get("isolation"), "materials-manifest.isolation")
        sim_manifest = bool(man.get("simulated")) or man_iso == "simulation"
        simulated = bool(a.rehearsal or sim_manifest)
        mode = "rehearsal" if a.rehearsal else ("simulation" if simulated else "formal")
        out = {"standard": man.get("standard"), "schema": "zst-materials/1.1",
               "checker_version": VERSION, "project_id": man.get("project_id"),
               "isolation": man_iso, "as_of": str(today),
               "mode": mode,
               "simulated": simulated,
               "materials": res, "summary": summary,
               "next_round": ["格式内容细则", "匿名信息深查", "签字盖章核验"]}
        Path(a.out_json).write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        md = report(res, summary, str(today), a.materials_dir, a.rehearsal,
                    simulated=simulated, mode=mode)
        if a.out_md:
            Path(a.out_md).write_text(md, encoding="utf-8")
        print(json.dumps({"mode": "check", "summary": summary}, ensure_ascii=False))
    else:
        print(json.dumps(link_env(a.result, a.env, a.out), ensure_ascii=False))


if __name__ == "__main__":
    main()