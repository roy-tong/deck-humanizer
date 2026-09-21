#!/usr/bin/env python3
"""Locate AI-flavor / translationese / deck-usability problems in slide copy.

Input can be:
  - a Markdown or plain-text deck outline (.md / .txt)
  - a deck JSON file with a "slides" array (.json)
  - a Python deck content file holding a list-of-dict DECK (.py)

The script never rewrites anything. It reports WARN / HINT findings with
slide and field locations, for a human (or a model) to review against the
misfire-protection rules in SKILL.md before editing.

Usage:
    python3 check_deck_copy.py <file>

Exit codes: 0 = ran fine (findings or not), 2 = usage / file error.
Zero third-party dependencies; runs on a bare python3.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

# --------------------------------------------------------------------------
# Field classification
# --------------------------------------------------------------------------

TITLE_KEYS = {"title", "headline", "main_title"}
NOTES_KEYS = {"notes", "note_speaker", "speaker_notes", "speech", "script"}
# Structural / design-token keys that never carry reviewable copy.
SKIP_KEYS = {
    "id", "type", "kind", "section", "slug", "tone", "style", "image",
    "imageAlt", "image_alt", "alt", "src", "file", "url", "icon", "color",
    "theme", "accent", "layout", "template", "version", "projectId",
    "dataVersion", "aspectRatio", "language", "defaultMode", "usedIn",
    "name", "key", "ref", "anchor", "cols", "y", "h", "w", "x", "span",
    "display", "value",  # value/display are metric fields; numbers, not prose
}

EN_WHITELIST = {
    "AI", "API", "SDK", "VR", "AR", "MR", "XR", "3D", "2D", "GPU", "CPU",
    "NPU", "BOM", "CEO", "CTO", "COO", "CFO", "CMO", "APP", "App", "H5",
    "SaaS", "PaaS", "IaaS", "CRM", "ERP", "KPI", "OKR", "GMV", "DAU", "MAU",
    "WAU", "ROI", "LTV", "CAC", "PRD", "MRD", "DEMO", "Demo", "demo", "BP",
    "IPO", "NPS", "IoT", "OS", "PC", "URL", "JSON", "YAML", "PDF", "HTML",
    "CSS", "JS", "TS", "IT", "DX", "UX", "UI", "QA", "ARPU", "POS", "OTP",
    "NFC", "SIM", "SMS", "CDN", "SLA", "QPS", "TPS", "KOL", "SEO", "SEM",
    "CMS", "TMS", "WMS", "SKU", "SPU", "O2O", "B2B", "B2C", "C2C", "GTM",
    "PMF", "LLM", "GPT", "AGI", "ML", "CV", "NLP", "RL", "Web", "Agent",
    "APOP", "FAQ", "P0", "P1", "P2", "bug", "Bug",
}

# A page title only counts as a direct member of the slide-root dict (or the
# deck-meta dict). Deeper "title"-ish keys are card / row / column headers and
# get the milder "card" treatment. Depth = list nesting since the root dict.
TITLE_MAX_DEPTH = 0

# --------------------------------------------------------------------------
# Pattern tables
# --------------------------------------------------------------------------

TIER1_PATTERNS: list[tuple[str, str, str]] = [
    # (regex, family, message)
    (r"重新定义", "定位拔高", "删掉，直接说改变了什么"),
    (r"颠覆", "定位拔高", "说清取代了谁的什么"),
    (r"(引领|领跑|树立标杆)", "定位拔高", "删，或给出可验证的第一"),
    (r"(新纪元|新篇章|新时代|元年)", "定位拔高", "删"),
    (r"迈入|开启.{0,8}(之旅|之门|新篇)", "定位拔高", "删，写当前要做的事"),
    (r"下一代(产品|平台|解决方案|体验|模式)", "定位拔高", "删，说这一代做什么；字面义（下一代模型）放行"),
    (r"(旨在|致力于)", "定位拔高", "删，直接写做出来的事"),
    (r"(深耕|擘画)", "定位拔高", "写实际动作：签了谁、铺了几个城市"),
    (r"(千行百业|万物互联)", "定位拔高", "删"),
    (r"(未来可期|拭目以待|星辰大海)", "定位拔高", "删"),
    (r"赋能", "商业黑话", "帮、让……能"),
    (r"助力", "商业黑话", "帮"),
    (r"抓手", "商业黑话", "办法、手段"),
    (r"闭环", "商业黑话", "完整流程（技术固定术语『交易闭环』放行）"),
    (r"沉淀", "商业黑话", "积累、记录下来"),
    (r"(对齐|拉齐|拉通)", "商业黑话", "统一（『字节对齐』等字面技术义放行）"),
    (r"触达", "商业黑话", "联系到、到达"),
    (r"心智", "商业黑话", "印象、认知"),
    (r"降本增效", "商业黑话", "省钱提速，最好直接给数字"),
    (r"(一站式|全方位|多维度)", "商业黑话", "删，写具体覆盖哪些"),
    (r"(深度整合|深度融合)", "商业黑话", "接通、合在一起"),
    (r"(生态协同|构建生态)", "商业黑话", "写清谁和谁合作做什么"),
    (r"(底层逻辑|顶层设计)", "商业黑话", "原理、整体规划"),
    (r"(值得注意的是|不难发现|由此可见|综上所述|总而言之|总的来说)", "元话语", "删，页面没有空间放这些"),
    (r"首先[，,、].{0,32}其次", "承接词进要点", "删承接词，页序即逻辑"),
]

BINARY_PATTERNS: list[tuple[str, str]] = [
    (r"不是.{1,24}(而是|，而是|。而是|，是)", "不是 X，而是 Y"),
    (r"不仅仅?.{1,24}(更是|而是)", "不仅仅是……更是……"),
    (r"与其.{1,20}(不如|毋宁)", "与其 X，不如 Y"),
    (r"真正的.{0,16}不是", "真正的 X 不是……"),
    (r".{1,10}不行[，,].{1,10}才行", "X 不行，Y 才行"),
    (r"要的是.{1,16}[，,]?不是", "要的是 X，不是 Y"),
]

SLOGAN_PATTERNS: list[tuple[str, str]] = [
    (r"让(每一|每个|每次|每一笔|每一天).{0,14}(都|成为|变成|化作)", "让每一 X 都……"),
    (r"让.{1,16}成为可能", "让……成为可能"),
    (r"通往.{1,14}的(注脚|钥匙|桥梁|入口)", "通往……的注脚/钥匙"),
    (r"(一起|携手|共同)(见证|开启|迈入|拥抱|打造)", "携手/共同见证"),
    (r"(未来可期|拭目以待|无限可能|星辰大海)", "未来可期类"),
]

TITLE_TOPIC_PATTERNS: list[tuple[str, str]] = [
    (
        r"^(市场|产品|团队|公司|竞品|竞争|对手|商业模式|盈利模式|融资|规划|路线图|愿景|使命|"
        r"技术|架构|运营|增长|数据|用户|客户|渠道|供给|需求|风险|背景|现状|方案|价值|服务|"
        r"平台|生态)(分析|介绍|概述|说明|情况|盘点|梳理|洞察|研究|简述|定位|策略|打法|机会)?$",
        "纯主题词标题",
    ),
    (r"(之道|之路|新篇章|新时代|新纪元|蓝图|展望|启航|扬帆)$", "口号式后缀"),
]

TRANSLATIONESE_PATTERNS: list[tuple[str, str]] = [
    (r"基于.{1,18}通过.{1,18}(实现|完成|达成|打造|构建)", "基于…通过…来实现…"),
    (r"对于.{1,14}而言", "对于……而言"),
    (r"在.{1,10}方面", "在……方面（确认是否可删）"),
    (r"(进行|实现|完成|开展|具有)了?(一[次项个]?)?(全面)?(的)?(优化|升级|改造|梳理|整合|分析|研究|建设)", "名词化空动词"),
    (r"(?:[^，。；、！？：:+/=&→·]{1,24}的){3,}", "长定语链（连续三个『的』）"),
]

UNSOURCED_SUPER_PATTERN = r"(行业第一|业界领先|遥遥领先|全球首创|海量用户|海量数据|数以亿计|史无前例|前所未有|现象级)"

NOTES_READALOUD_PATTERNS: list[tuple[str, str]] = [
    (r"本页将", "书面开场『本页将』"),
    (r"这一页(将|主要)?(介绍|阐述|说明|展示)", "书面介绍腔"),
    (r"接下来我们(一起)?(来)?看", "『接下来让我们看』"),
    (r"首先[，,].{0,40}其次", "首先/其次机械排列"),
    (r"(综上所述|总而言之|由此可以看出)", "总结腔"),
    (r"(感谢聆听|谢谢大家|我的(分享|汇报)(到此|结束))", "谢幕腔"),
]

TITLE_HINT_LEN = 18  # weighted chars
TITLE_WARN_LEN = 26
BULLET_GROUP_WARN = 5
BULLET_LINE_HINT = 34
NOTES_OVERLAP_HINT = 0.55

# --------------------------------------------------------------------------
# Text units
# --------------------------------------------------------------------------


class Unit:
    __slots__ = ("slide", "path", "kind", "text")

    def __init__(self, slide: str, path: str, kind: str, text: str):
        self.slide = slide
        self.path = path
        self.kind = kind  # title / notes / bullet / para
        self.text = text


def clean_str(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip()


def visual_len(s: str) -> int:
    """Rough rendered width: CJK chars count 1, latin/digit runs count half."""
    width = 0
    for token in re.findall(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]|[A-Za-z0-9 .\-+/]+", s):
        if re.match(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]", token):
            width += 1
        else:
            width += max(1, round(len(token) / 2))
    return width


# --------------------------------------------------------------------------
# Loaders: each yields (slide_label, unit) tuples
# --------------------------------------------------------------------------


def classify_key(key: str, depth: int) -> str:
    if key in TITLE_KEYS:
        return "title" if depth <= TITLE_MAX_DEPTH else "card"
    if key in NOTES_KEYS or key == "notes":
        return "notes"
    return "para"


def walk_value(value, slide: str, path: str, units: list[Unit], key: str = "", depth: int = 0) -> None:
    """Walk a decoded-JSON / normalized value, collecting text units."""
    if isinstance(value, str):
        text = clean_str(value)
        if text:
            units.append(Unit(slide, path, classify_key(key, depth), text))
    elif isinstance(value, list):
        str_items = [clean_str(v) for v in value if isinstance(v, str) and clean_str(v)]
        if str_items and len(str_items) == len(
            [v for v in value if v is None or isinstance(v, str)]
        ):
            for idx, item in enumerate(str_items):
                units.append(Unit(slide, f"{path}[{idx}]", "bullet", item))
        else:
            for idx, item in enumerate(value):
                walk_value(item, slide, f"{path}[{idx}]", units, key, depth + 1)
    elif isinstance(value, dict):
        # dict children are classified at the dict's own depth: a title-keyed
        # string near the slide root is a page title; deeper ones are cards
        for k, v in value.items():
            if str(k) in SKIP_KEYS:
                continue
            walk_value(v, slide, f"{path}.{k}", units, str(k), depth)


def load_json(path: Path) -> list[Unit]:
    data = json.loads(path.read_text(encoding="utf-8"))
    slides = None
    if isinstance(data, dict):
        slides = data.get("slides")
    elif isinstance(data, list):
        slides = data
    units: list[Unit] = []
    if isinstance(slides, list):
        for idx, slide in enumerate(slides, start=1):
            label = f"slide {idx}"
            if isinstance(slide, dict):
                sid = slide.get("id") or slide.get("slug")
                if isinstance(sid, str):
                    label = sid
            walk_value(slide, label, f"slides[{idx - 1}]", units)
    elif isinstance(data, dict):
        walk_value(data, "deck", "deck", units)
    return units


def _py_const_str(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _walk_py(value, slide: str, path: str, units: list[Unit], key: str = "", depth: int = 0) -> None:
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        text = clean_str(value.value)
        if text:
            units.append(Unit(slide, path, classify_key(key, depth), text))
    elif isinstance(value, ast.List):
        elements = value.elts
        consts = [e for e in elements if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        if consts and len(consts) == len(elements):
            for idx, e in enumerate(consts):
                units.append(Unit(slide, f"{path}[{idx}]", "bullet", clean_str(e.value)))
        else:
            for idx, e in enumerate(elements):
                _walk_py(e, slide, f"{path}[{idx}]", units, key, depth + 1)
    elif isinstance(value, ast.Dict):
        for k, v in zip(value.keys, value.values):
            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                if k.value in SKIP_KEYS:
                    continue
                _walk_py(v, slide, f"{path}.{k.value}", units, k.value, depth)
            else:
                _walk_py(v, slide, path, units, key, depth)
    elif isinstance(value, (ast.Tuple, ast.Set)):
        for idx, e in enumerate(value.elts):
            _walk_py(e, slide, f"{path}[{idx}]", units, key, depth + 1)


def load_python(path: Path) -> list[Unit]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    candidates: list[ast.List] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.List):
            if all(isinstance(e, ast.Dict) for e in node.value.elts) and len(node.value.elts) >= 2:
                candidates.append(node.value)
    units: list[Unit] = []
    if candidates:
        deck_list = max(candidates, key=lambda l: len(l.elts))
        for idx, slide in enumerate(deck_list.elts, start=1):
            _walk_py(slide, f"slide {idx}", f"DECK[{idx - 1}]", units)
    else:
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                _walk_py(node, f"line {node.lineno}", f"py@{node.lineno}", units)
    return units


NOTES_MARKER = re.compile(r"^(备注|讲者备注|演讲备注|Notes?)\s*[:：]?\s*$")
BULLET_LINE = re.compile(r"^\s*(?:[-*•·]|\d+[.、)])\s+")
HEADING_LINE = re.compile(r"^#{1,4}\s+\S")
RULE_LINE = re.compile(r"^(---+|===+|\*\*\*)\s*$")


def load_text(path: Path) -> list[Unit]:
    """Markdown / plain-text outline: headings and horizontal rules split slides;
    a lone '备注 / Notes' line switches the following lines into speaker notes."""
    lines = [l.rstrip("\n") for l in path.read_text(encoding="utf-8").splitlines()]
    units: list[Unit] = []
    blocks: list[dict] = []
    cur: dict = {"title": None, "lines": []}
    in_code = False
    for line in lines:
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if HEADING_LINE.match(line) or RULE_LINE.match(line.strip()):
            blocks.append(cur)
            cur = {"title": None, "lines": []}
            if HEADING_LINE.match(line):
                cur["title"] = line.lstrip("#").strip()
            continue
        cur["lines"].append(line)
    blocks.append(cur)

    sidx = 0
    for block in blocks:
        has_body = block["title"] or any(l.strip() for l in block["lines"])
        if not has_body:
            continue
        sidx += 1
        slide = f"slide {sidx}"
        if block["title"]:
            units.append(Unit(slide, f"block[{sidx}].title", "title", clean_str(block["title"])))
        in_notes = False
        bidx = 0
        for line in block["lines"]:
            stripped = line.strip()
            if not stripped:
                continue
            if NOTES_MARKER.match(stripped):
                in_notes = True
                continue
            if BULLET_LINE.match(line):
                units.append(
                    Unit(slide, f"block[{sidx}].bullet[{bidx}]", "bullet", clean_str(BULLET_LINE.sub("", line)))
                )
                bidx += 1
            elif in_notes:
                units.append(Unit(slide, f"block[{sidx}].notes", "notes", clean_str(line)))
            else:
                units.append(Unit(slide, f"block[{sidx}].para", "para", clean_str(line)))
    return units


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

Finding = tuple[str, str, str, str, str]  # level, slide, path, message, snippet


def snippet(text: str, limit: int = 60) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def latin_ratio(text: str) -> float:
    latin = len(re.findall(r"[A-Za-z]", text))
    return latin / max(1, len(re.sub(r"\s", "", text)))


URL_OR_MAIL = re.compile(r"https?://\S+|[\w.+-]+@[\w.-]+|\b[\w-]+(?:\.[\w-]+)+(/\S*)?")
QUOTED_SPAN = re.compile(r"[「『\"“]([^」』\"”]+)[」』\"”]")


def find_mixed_en(text: str) -> list[str]:
    """Lowercase English phrases embedded in a Chinese sentence = translationese."""
    if latin_ratio(text) > 0.8:
        return []  # whole unit is English; not a mixing case
    scrubbed = URL_OR_MAIL.sub(" ", text)
    scrubbed = QUOTED_SPAN.sub(" ", scrubbed)  # cited words / quotes stay as-is
    hits: list[str] = []
    for run in re.findall(r"[A-Za-z][A-Za-z'\-]+(?:\s+[A-Za-z][A-Za-z'\-]+)*", scrubbed):
        words = run.split()
        if all(w in EN_WHITELIST for w in words):
            continue
        if all(w[:1].isupper() or w.isupper() for w in words):
            continue  # proper noun / product name, keep
        lower_words = [w for w in words if w.islower() and len(w) >= 3 and w not in EN_WHITELIST]
        if lower_words:
            hits.append(run)
    return hits


def char_bigrams(s: str) -> list[str]:
    s = re.sub(r"\s", "", s)
    return [s[i : i + 2] for i in range(len(s) - 1)]


def overlap_ratio(a: str, b: str) -> float:
    ga, gb = char_bigrams(a), char_bigrams(b)
    if not ga or not gb:
        return 0.0
    from collections import Counter

    ca, cb = Counter(ga), Counter(gb)
    inter = sum((ca & cb).values())
    return inter / min(len(ga), len(gb))


def run_checks(units: list[Unit], placeholder_count: int = 0) -> list[Finding]:
    findings: list[Finding] = []
    add = findings.append

    tier1_per_slide: dict[str, int] = {}
    binary_per_slide: dict[str, int] = {}
    slogan_slides: list[str] = []

    for u in units:
        # --- Tier 1 words -------------------------------------------------
        tier1_hits: list[str] = []
        for pat, family, msg in TIER1_PATTERNS:
            m = re.search(pat, u.text)
            if m:
                tier1_hits.append(m.group(0))
                level = "WARN" if u.kind == "title" else "HINT"
                add((level, u.slide, u.path, f"{family}『{m.group(0)}』：{msg}", snippet(u.text)))
        if tier1_hits:
            tier1_per_slide[u.slide] = tier1_per_slide.get(u.slide, 0) + len(tier1_hits)

        # --- binary skeleton ----------------------------------------------
        for pat, label in BINARY_PATTERNS:
            m = re.search(pat, u.text)
            if m:
                binary_per_slide[u.slide] = binary_per_slide.get(u.slide, 0) + 1
                level = "WARN" if u.kind == "title" else "HINT"
                add(
                    (
                        level,
                        u.slide,
                        u.path,
                        f"二元对比骨架（{label}）：删前半句直接写 Y；表格对照列除外",
                        snippet(u.text),
                    )
                )
                break

        # --- slogan endings ------------------------------------------------
        for pat, label in SLOGAN_PATTERNS:
            m = re.search(pat, u.text)
            if m:
                slogan_slides.append(u.slide)
                add(
                    (
                        "WARN",
                        u.slide,
                        u.path,
                        f"金句收尾（{label}）：换成可验证的判断或事实",
                        snippet(u.text),
                    )
                )
                break

        # --- translationese --------------------------------------------------
        for pat, label in TRANSLATIONESE_PATTERNS:
            if re.search(pat, u.text):
                add(("HINT", u.slide, u.path, f"翻译腔：{label}", snippet(u.text)))
        passive = re.findall(r"被[\u4e00-\u9fff]{1,6}", u.text)
        if len(passive) >= 3:
            add(("HINT", u.slide, u.path, f"被动堆砌（{len(passive)} 处『被』）：改主动", snippet(u.text)))

        # --- mixed English --------------------------------------------------
        for run in find_mixed_en(u.text):
            add(
                (
                    "HINT",
                    u.slide,
                    u.path,
                    f"疑似中英混杂直译『{run}』：改中文直说；产品/协议专名与行业缩写可保留",
                    snippet(u.text),
                )
            )

        # --- unsourced superlatives ------------------------------------------
        m = re.search(UNSOURCED_SUPER_PATTERN, u.text)
        if m:
            add(
                (
                    "WARN" if u.kind == "title" else "HINT",
                    u.slide,
                    u.path,
                    f"无源最高级『{m.group(0)}』：给数据+来源，或改【待填】/删",
                    snippet(u.text),
                )
            )

        # --- title-specific ---------------------------------------------------
        if u.kind == "title":
            w = visual_len(u.text)
            if w > TITLE_WARN_LEN:
                add(("WARN", u.slide, u.path, f"标题过长（约 {w} 字宽 > {TITLE_WARN_LEN}）：还在描述，不在断言", snippet(u.text)))
            elif w > TITLE_HINT_LEN:
                add(("HINT", u.slide, u.path, f"标题偏长（约 {w} 字宽）：考虑压到 16 字内", snippet(u.text)))
            for pat, label in TITLE_TOPIC_PATTERNS:
                if re.search(pat, u.text):
                    add(("HINT", u.slide, u.path, f"主题式标题（{label}）：写结论不写主题", snippet(u.text)))
                    break

        # --- notes-specific -----------------------------------------------------
        if u.kind == "notes":
            for pat, label in NOTES_READALOUD_PATTERNS:
                if re.search(pat, u.text):
                    add(("HINT", u.slide, u.path, f"备注念稿信号：{label}；备注要像说话", snippet(u.text)))
                    break

        # --- bullet-specific ------------------------------------------------------
        if u.kind == "bullet" and visual_len(u.text) > BULLET_LINE_HINT:
            add(("HINT", u.slide, u.path, f"要点偏长（约 {visual_len(u.text)} 字宽）：渲染后可能超过两行", snippet(u.text)))

    # --- notes duplicating the slide ------------------------------------------
    by_slide: dict[str, list[Unit]] = {}
    for u in units:
        by_slide.setdefault(u.slide, []).append(u)
    for slide, sus in by_slide.items():
        notes = [u for u in sus if u.kind == "notes" and len(u.text) >= 20]
        others = [u for u in sus if u.kind != "notes"]
        if not notes or not others:
            continue
        slide_text = " ".join(u.text for u in others)
        for n in notes:
            if overlap_ratio(n.text, slide_text) > NOTES_OVERLAP_HINT:
                add(("HINT", slide, n.path, "备注疑似复读页面文字：讲这页为什么存在、怎么过渡、可能被追问什么", snippet(n.text)))

    # --- per-slide density ------------------------------------------------------
    for slide, count in tier1_per_slide.items():
        if count >= 3:
            add(("WARN", slide, "-", f"本页 AI 高频词密集（{count} 处 Tier 1）：建议按 standard 力度整页清洗", ""))
    for slide, count in binary_per_slide.items():
        if count >= 2:
            add(("WARN", slide, "-", f"本页二元对比骨架 {count} 处：deck 里密度阈值从严，逐处删前半句", ""))

    # --- slogan-ending habit across slides ----------------------------------------
    if len(set(slogan_slides)) >= 3:
        add(("WARN", "-", "-", f"金句收尾成癖：{len(set(slogan_slides))} 页命中口号模板；全 deck 不得用同款句式收尾", ""))
    elif len(set(slogan_slides)) == 2:
        add(("HINT", "-", "-", "两页命中金句收尾模板：检查是否为同款句式", ""))

    if placeholder_count:
        findings.append(("INFO", "-", "-", f"检测到 {placeholder_count} 处待填位：按事实边界保留，不编数值、不删板块", ""))
    return findings


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: check_deck_copy.py <file>   # .md/.txt/.json/.py", file=sys.stderr)
        return 2
    path = Path(sys.argv[1]).expanduser()
    if not path.exists():
        print(f"File not found: {path}", file=sys.stderr)
        return 2

    try:
        if path.suffix.lower() == ".json":
            units = load_json(path)
        elif path.suffix.lower() == ".py":
            units = load_python(path)
        else:
            units = load_text(path)
    except (json.JSONDecodeError, SyntaxError, UnicodeDecodeError) as exc:
        print(f"Failed to parse {path}: {exc}", file=sys.stderr)
        return 2

    if not units:
        print("No text units found. Supported: deck JSON with slides[], Python DECK list, or slide outline text.")
        return 0

    findings = run_checks(units, placeholder_count=len(re.findall(r"【待填】", path.read_text(encoding="utf-8"))))
    warn = sum(1 for f in findings if f[0] == "WARN")
    hint = sum(1 for f in findings if f[0] == "HINT")

    print(f"{path.name}: {len(units)} text units, {warn} WARN, {hint} HINT")
    print("Hints locate problems for review; never rewrite mechanically from this output.")
    if not findings:
        print("OK: no deterministic deck-copy hints found")
        return 0
    for level, slide, loc, message, snip in findings:
        where = slide if slide != "-" else "deck"
        print(f"[{level}] {where} {loc}: {message}")
        if snip:
            print(f"    -> {snip}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
