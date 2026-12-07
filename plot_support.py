"""Notebook 图表专用的中文字体与展示名称。"""

from pathlib import Path
import sys

from matplotlib import font_manager, rcParams


_MAC_FAMILIES = ("PingFang SC", "Heiti SC", "Songti SC", "Arial Unicode MS")
_WINDOWS_FAMILIES = ("Microsoft YaHei", "Microsoft YaHei UI", "SimHei")
_CJK_FAMILIES = ("Noto Sans CJK SC", "Source Han Sans SC", "Noto Sans SC")
_SYSTEM_FAMILIES = {
    "darwin": (*_MAC_FAMILIES, *_CJK_FAMILIES, *_WINDOWS_FAMILIES),
    "win32": (*_WINDOWS_FAMILIES, *_CJK_FAMILIES, *_MAC_FAMILIES),
}
_REQUIRED_GLYPHS = {ord(char) for char in "选前常态期研究阶段协同传播异常账号识别发帖量（条）Bluesky0123456789"}
PLOTLY_FONT_FAMILY = ", ".join((*_MAC_FAMILIES[:2], *_WINDOWS_FAMILIES[:1], *_CJK_FAMILIES,
                               "Arial Unicode MS", "sans-serif"))


DISPLAY_LABELS = {
    "phase": {"outside": "研究时段外"},
    "relevance": {
        "related": "相关",
        "uncertain": "不确定",
        "weakly_related": "弱相关",
        "model_unavailable": "模型不可用",
        "not_applicable_text": "不适用（无有效正文）",
    },
    "account": {
        "anomaly_top": "异常候选账号",
        "scored_reference": "已评分参照账号",
        "unscored": "未评分账号",
    },
    "family": {
        "same_text": "同文",
        "same_link": "同链",
        "same_hashtag": "同话题标签",
        "same_reply": "同回复对象",
        "same_quote": "同引用对象",
        "semantic": "语义协同",
        "combined": "综合协同",
    },
    "layer": {
        "exact_text": "精确同文",
        "exact_text_no_url": "去链接精确同文",
        "near_duplicate": "近重复文本",
        "shared_url": "共享链接",
        "shared_hashtag": "共享话题标签",
        "hashtag_jaccard": "话题标签集合相似",
        "shared_reply": "共享回复对象",
        "shared_reply_parent": "共享直接回复帖",
        "shared_reply_root": "共享根帖",
        "shared_reply_did": "共享回复对象账号",
        "shared_quote": "共享引用帖",
        "semantic": "语义相似",
        "combined": "综合协同",
    },
    "sentiment": {"positive": "正向", "neutral": "中性", "negative": "负向", "unknown": "未知"},
    "stance": {
        "support": "支持",
        "oppose": "反对",
        "unclear": "立场不明确",
        "no_clear_stance": "立场不明确",
        "conflict_uncertain": "冲突未判定",
        "low_confidence": "低置信度",
        "uncertain": "不确定",
        "unknown": "未知",
    },
    "target": {"Democratic Party": "民主党", "Republican Party": "共和党"},
    "interaction": {"like_count": "点赞数", "reply_count": "回复数",
                    "repost_count": "转发数", "quote_count": "引用数"},
    "matching": {"post_count": "发帖数", "active_days": "活跃天数",
                 "posts_per_active_day": "活跃日平均发帖数"},
    "account_coordination": {
        "unscored": "未评分账号",
        "anomaly_and_coord": "异常候选且参与重复协同",
        "anomaly_only": "异常候选且未参与重复协同",
        "coord_only": "已评分参照且参与重复协同",
        "comparison": "已评分参照且未参与重复协同",
    },
    "statistic": {"T1": "符合重复规则的账号对数", "T2": "符合重复规则的账号对的事件数之和"},
}


def display_label(value, category):
    """仅转换已知展示类别，保留未知标签、原始词和标识符。"""
    return DISPLAY_LABELS[category].get(value, value) if isinstance(value, str) else value


def _usable_face(families):
    for family in dict.fromkeys(families):
        try:
            path = font_manager.findfont(
                font_manager.FontProperties(family=[family]), fallback_to_default=False,
            )
            # get_font preserves the face index supplied by findfont for TTC/OTC collections.
            face = font_manager.get_font(path)
        except (OSError, RuntimeError, ValueError):
            continue
        glyphs = face.get_charmap()
        if family == face.family_name and _REQUIRED_GLYPHS <= glyphs.keys():
            return family, 0x2212 in glyphs
    return None


def _register_fonts(paths):
    manager = font_manager.fontManager
    known = {entry.fname for entry in manager.ttflist}
    names = []
    for path in sorted(map(str, paths)):
        if path in known:
            continue
        before = len(manager.ttflist)
        try:
            manager.addfont(path)
        except (OSError, RuntimeError, ValueError):
            continue
        known.add(path)
        names.extend(entry.name for entry in manager.ttflist[before:])
    return names


def configure_plotting(project_root=None):
    """选择能实际加载中文及拉丁字形的字体，并配置当前 Kernel。"""
    preferred = _SYSTEM_FAMILIES.get(sys.platform, (*_CJK_FAMILIES, *_WINDOWS_FAMILIES, *_MAC_FAMILIES))
    choice = _usable_face(preferred)
    if not choice and project_root is not None:
        folder = Path(project_root) / "resources" / "fonts"
        font_paths = [path for path in folder.glob("*")
                      if path.suffix.lower() in {".ttf", ".otf", ".ttc", ".otc"}]
        names = _register_fonts(font_paths)
        local_paths = {str(path) for path in font_paths}
        names.extend(entry.name for entry in font_manager.fontManager.ttflist if entry.fname in local_paths)
        choice = _usable_face((*preferred, *names))
    if not choice:
        names = _register_fonts(font_manager.findSystemFonts())
        choice = _usable_face((*preferred, *names, *font_manager.fontManager.get_font_names()))
    if not choice:
        raise RuntimeError("未找到可显示中文的绘图字体。请在系统安装 Noto Sans CJK SC 或思源黑体，然后重启 Jupyter Kernel。")

    family, has_minus = choice
    rcParams["font.family"] = ["sans-serif"]
    rcParams["font.sans-serif"] = [family, "DejaVu Sans"]
    rcParams["axes.unicode_minus"] = has_minus
    print(f"图表字体：{family}")
    return family
