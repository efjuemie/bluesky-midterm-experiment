"""04/05/06/10/11 共用的协同事件、家族和重复边规则。

本模块只放跨 Notebook 必须一致的纯规则。候选生成、模型推理和展示仍留在
Notebook 中；所有时间均按 UTC 计算，事件锚点是确认共同传播的较晚帖子时间。
"""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json
import re
import unicodedata
from pathlib import Path
from typing import Iterable, Mapping

import numpy as np
import pandas as pd

try:
    from numba import njit
except ImportError:  # 允许只使用纯 Python 规则函数的最小环境导入模块。
    njit = None

from experiment_support import atomic_json, atomic_write, digest


FAMILY_BY_LAYER = {
    "exact_text": "same_text",
    "exact_text_no_url": "same_text",
    "near_duplicate": "same_text",
    "shared_url": "same_link",
    "shared_hashtag": "same_hashtag",
    "hashtag_jaccard": "same_hashtag",
    "shared_reply": "same_reply",
    "shared_reply_parent": "same_reply",
    "shared_reply_root": "same_reply",
    "shared_reply_did": "same_reply",
    "shared_quote": "same_quote",
    "semantic": "semantic",
    "combined": "combined",
}

TEXT_LAYERS = frozenset({"exact_text", "exact_text_no_url", "near_duplicate", "semantic"})
EXACT_TEXT_LAYERS = frozenset({"exact_text", "exact_text_no_url"})
STRUCTURED_LAYERS = frozenset({
    "shared_url", "shared_hashtag", "hashtag_jaccard", "shared_reply", "shared_quote",
})

PAIR_COLUMNS = [
    "layer", "family", "sublayer", "window_seconds", "source_did", "target_did",
    "object_key", "post_uri_early", "post_uri_late", "post_a", "post_b",
    "event_start_utc", "event_end_utc", "time_gap_seconds", "local_date", "score",
]
EVENT_COLUMNS = [
    "layer", "family", "sublayer", "window_seconds", "event_id", "source_did",
    "target_did", "object_key", "event_start_utc", "event_anchor_utc", "event_end_utc",
    "event_last_evidence_utc", "time_gap_seconds", "pair_count", "score", "local_date",
    "phase",
]
MEMBER_COLUMNS = ["event_id", "post_uri", "role"]
EVIDENCE_COLUMNS = [
    "event_id", "layer", "family", "sublayer", "object_key", "post_a", "post_b", "score",
]
EDGE_COLUMNS = [
    "layer", "family", "sublayer", "window_seconds", "source_did", "target_did",
    "event_count", "distinct_objects", "active_days", "median_time_gap", "passes_repeat_rule",
]


def family_for(layer: object) -> str:
    """将检测子层映射到六类一级家族。未知值不静默猜测。"""
    name = str(layer)
    if name not in FAMILY_BY_LAYER:
        raise ValueError(f"未知协同层 {name!r}，请先登记到 FAMILY_BY_LAYER。")
    return FAMILY_BY_LAYER[name]


def canonical_pair(left: object, right: object) -> tuple[str, str]:
    left, right = str(left), str(right)
    return (left, right) if left <= right else (right, left)


def canonical_post_pair(left: object, right: object) -> tuple[str, str]:
    left, right = str(left), str(right)
    return (left, right) if left <= right else (right, left)


_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_WORD_RE = re.compile(r"[\w]+", re.UNICODE)
_MEANINGFUL_RE = re.compile(r"[^\W_]", re.UNICODE)


def normalized_text(value: object, remove_urls: bool = False) -> str:
    """生成稳定文本视图；不会把清理后的视图写回原始正文。"""
    text = "" if value is None or pd.isna(value) else str(value)
    text = unicodedata.normalize("NFKC", text).casefold()
    if remove_urls:
        text = _URL_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def meaningful_text(value: object) -> str:
    """去 URL，并只保留可计入资格的字母/数字字符和空白。"""
    text = normalized_text(value, remove_urls=True)
    text = "".join(ch if _MEANINGFUL_RE.match(ch) or ch.isspace() else " " for ch in text)
    return re.sub(r"\s+", " ", text).strip()


def text_coordination_stats(value: object) -> tuple[int, int]:
    text = meaningful_text(value)
    return len(_WORD_RE.findall(text)), len(_MEANINGFUL_RE.findall(text))


def eligible_text_coordination(value: object, min_words: int = 4, min_chars: int = 20) -> bool:
    """文本型协同资格：至少 4 个有效词或 20 个有效字符。"""
    words, chars = text_coordination_stats(value)
    return words >= int(min_words) or chars >= int(min_chars)


def is_short_text(value: object, min_words: int = 4, min_chars: int = 20) -> bool:
    return not eligible_text_coordination(value, min_words=min_words, min_chars=min_chars)


def iter_rolling_pairs(
    frame: pd.DataFrame,
    object_col: str,
    window_seconds: int,
    *,
    include_same_author: bool = False,
    chunk_size: int = 50_000,
):
    """按对象和时间流式生成候选分块，不把全部配对保存在 Python 列表。"""
    required = {"post_uri", "author_did", "created_at_utc", object_col}
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise KeyError(f"候选输入缺少字段：{', '.join(missing)}")
    if int(window_seconds) <= 0 or int(chunk_size) <= 0:
        raise ValueError("window_seconds 与 chunk_size 必须为正数。")
    available = frame.dropna(subset=list(required)).copy()
    available["created_at_utc"] = pd.to_datetime(available["created_at_utc"], utc=True, errors="coerce")
    available = available.dropna(subset=["created_at_utc"])
    available = available.drop_duplicates([object_col, "post_uri"])
    available = available.sort_values([object_col, "created_at_utc", "post_uri"], kind="mergesort")
    rows: list[dict] = []
    for object_key, group in available.groupby(object_col, sort=True, dropna=False):
        columns = ["post_uri", "author_did", "created_at_utc"]
        if "local_date" in group:
            columns.append("local_date")
        records = group[columns].itertuples(index=False, name=None)
        records = list(records)
        right = 0
        for left, first in enumerate(records):
            left_time = first[2]
            if right < left + 1:
                right = left + 1
            while right < len(records) and (records[right][2] - left_time).total_seconds() <= int(window_seconds):
                right += 1
            for j in range(left + 1, right):
                second = records[j]
                if first[1] == second[1] and not include_same_author:
                    continue
                source_did, target_did = canonical_pair(first[1], second[1])
                post_a, post_b = canonical_post_pair(first[0], second[0])
                rows.append({
                    "layer": object_col, "family": FAMILY_BY_LAYER.get(object_col, "structured"),
                    "sublayer": object_col, "window_seconds": int(window_seconds),
                    "source_did": source_did, "target_did": target_did, "object_key": str(object_key),
                    "post_uri_early": first[0], "post_uri_late": second[0], "post_a": post_a, "post_b": post_b,
                    "event_start_utc": first[2], "event_end_utc": second[2],
                    "time_gap_seconds": (second[2] - first[2]).total_seconds(),
                    "local_date": second[3] if len(second) > 3 else pd.NaT, "score": np.nan,
                })
                if len(rows) >= int(chunk_size):
                    yield pd.DataFrame(rows, columns=PAIR_COLUMNS)
                    rows = []
    if rows:
        yield pd.DataFrame(rows, columns=PAIR_COLUMNS)


def rolling_pairs(
    frame: pd.DataFrame,
    object_col: str,
    window_seconds: int,
    include_same_author: bool = False,
    *,
    chunk_size: int = 50_000,
) -> pd.DataFrame:
    """兼容 Notebook 的 DataFrame 包装；正式大表优先使用 iter_rolling_pairs。"""
    pieces = list(iter_rolling_pairs(
        frame, object_col, window_seconds,
        include_same_author=include_same_author, chunk_size=chunk_size,
    ))
    if not pieces:
        return pd.DataFrame(columns=PAIR_COLUMNS)
    return pd.concat(pieces, ignore_index=True).drop_duplicates([
        "window_seconds", "source_did", "target_did", "object_key", "post_a", "post_b",
    ])


def _empty_events() -> pd.DataFrame:
    return pd.DataFrame(columns=EVENT_COLUMNS)


def _empty_members() -> pd.DataFrame:
    return pd.DataFrame(columns=MEMBER_COLUMNS)


def _empty_evidence() -> pd.DataFrame:
    return pd.DataFrame(columns=EVIDENCE_COLUMNS)


def _repeat_object_key(family: object, layer: object, object_key: object, *, family_level: bool) -> str | None:
    """为家族/综合重复边生成规范对象键，不改写证据中的原始键。"""
    family_name, layer_name = str(family), str(layer)
    if family_level and family_name == "same_text" and layer_name in EXACT_TEXT_LAYERS:
        normalized = normalized_text(object_key, remove_urls=True)
        return normalized or None
    return str(object_key)


def _as_utc(value: object) -> pd.Timestamp:
    return pd.Timestamp(value).tz_convert("UTC") if pd.Timestamp(value).tzinfo else pd.Timestamp(value, tz="UTC")


def _phase_for(anchor: pd.Timestamp, timezone: str, phases: Mapping[str, Iterable[str]] | None) -> tuple[str, str]:
    local_date = anchor.tz_convert(timezone).strftime("%Y-%m-%d")
    phase = "outside"
    if phases:
        for name, bounds in phases.items():
            start, end = list(bounds)
            if str(start) <= local_date <= str(end):
                phase = str(name)
                break
    return local_date, phase


def _event_id(grouping: tuple, anchor: pd.Timestamp, ordinal: int) -> str:
    payload = [str(x) for x in grouping] + [anchor.isoformat(), int(ordinal)]
    return sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:32]


def _prepare_candidates(candidates: pd.DataFrame) -> pd.DataFrame:
    if candidates is None or candidates.empty:
        return pd.DataFrame(columns=PAIR_COLUMNS)
    frame = candidates.copy()
    if "family" not in frame:
        frame["family"] = frame["layer"].map(family_for)
    if "post_a" not in frame or "post_b" not in frame:
        frame[["post_a", "post_b"]] = frame.apply(
            lambda row: pd.Series(canonical_post_pair(row["post_uri_early"], row["post_uri_late"])), axis=1
        )
    if "score" not in frame:
        frame["score"] = np.nan
    frame["event_start_utc"] = pd.to_datetime(frame["event_start_utc"], utc=True, errors="coerce")
    frame["event_end_utc"] = pd.to_datetime(frame["event_end_utc"], utc=True, errors="coerce")
    frame = frame.dropna(subset=[
        "layer", "family", "sublayer", "window_seconds", "source_did", "target_did", "object_key",
        "post_a", "post_b", "event_start_utc", "event_end_utc",
    ])
    frame = frame.loc[frame["source_did"].astype(str).ne(frame["target_did"].astype(str))]
    return frame.drop_duplicates([
        "layer", "family", "sublayer", "window_seconds", "source_did", "target_did",
        "object_key", "post_a", "post_b",
    ])


def anchor_events(
    candidates: pd.DataFrame,
    *,
    timezone: str = "America/New_York",
    phases: Mapping[str, Iterable[str]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """按固定首次锚点合并单子层事件，并返回成员/证据桥表。

    分组键包含家族、子层、窗口、账号对和具体对象。事件锚点为组内第一次
    候选的较晚时间；后续候选只能在 `anchor + window` 内归入，不能延长窗口。
    """
    frame = _prepare_candidates(candidates)
    if frame.empty:
        return _empty_events(), _empty_members(), _empty_evidence()
    grouping_columns = [
        "layer", "family", "sublayer", "window_seconds", "source_did", "target_did", "object_key",
    ]
    event_rows: list[dict] = []
    member_rows: list[dict] = []
    evidence_rows: list[dict] = []
    for grouping, group in frame.groupby(grouping_columns, sort=True, dropna=False):
        group = group.sort_values(["event_end_utc", "post_a", "post_b"], kind="mergesort")
        current: list[dict] = []
        anchor: pd.Timestamp | None = None
        ordinal = 0

        def flush(rows: list[dict], number: int) -> None:
            if not rows:
                return
            first = rows[0]
            anchor_time = _as_utc(first["event_end_utc"])
            event_id = _event_id(grouping, anchor_time, number)
            starts = [_as_utc(row["event_start_utc"]) for row in rows]
            ends = [_as_utc(row["event_end_utc"]) for row in rows]
            local_date, phase = _phase_for(anchor_time, timezone, phases)
            pair_keys = {(str(row["post_a"]), str(row["post_b"])) for row in rows}
            score_values = pd.to_numeric(pd.Series([row.get("score", np.nan) for row in rows]), errors="coerce")
            event_rows.append({
                "layer": grouping[0], "family": grouping[1], "sublayer": grouping[2],
                "window_seconds": int(grouping[3]), "event_id": event_id,
                "source_did": str(grouping[4]), "target_did": str(grouping[5]), "object_key": str(grouping[6]),
                "event_start_utc": min(starts), "event_anchor_utc": anchor_time,
                "event_end_utc": anchor_time, "event_last_evidence_utc": max(ends),
                "time_gap_seconds": float(pd.to_numeric(pd.Series([row.get("time_gap_seconds", np.nan) for row in rows]), errors="coerce").min()),
                "pair_count": len(pair_keys), "score": score_values.max(),
                "local_date": local_date, "phase": phase,
            })
            member_set = set()
            for row in rows:
                a, b = canonical_post_pair(row["post_a"], row["post_b"])
                pair = (a, b)
                evidence_rows.append({
                    "event_id": event_id, "layer": row["layer"], "family": row["family"],
                    "sublayer": row["sublayer"], "object_key": str(row["object_key"]),
                    "post_a": a, "post_b": b, "score": row.get("score", np.nan),
                })
                if (event_id, a, "a") not in member_set:
                    member_rows.append({"event_id": event_id, "post_uri": a, "role": "a"})
                    member_set.add((event_id, a, "a"))
                if (event_id, b, "b") not in member_set:
                    member_rows.append({"event_id": event_id, "post_uri": b, "role": "b"})
                    member_set.add((event_id, b, "b"))

        for row in group.to_dict("records"):
            current_time = _as_utc(row["event_end_utc"])
            window = int(row["window_seconds"])
            if anchor is None or (current_time - anchor).total_seconds() > window:
                flush(current, ordinal)
                ordinal += 1
                current = []
                anchor = current_time
            current.append(row)
        flush(current, ordinal)
    events = pd.DataFrame(event_rows, columns=EVENT_COLUMNS)
    members = pd.DataFrame(member_rows, columns=MEMBER_COLUMNS).drop_duplicates()
    evidence = pd.DataFrame(evidence_rows, columns=EVIDENCE_COLUMNS).drop_duplicates()
    return events, members, evidence


def repeat_edge_summary(
    events: pd.DataFrame,
    *,
    evidence: pd.DataFrame | None = None,
    min_repeat_events: int = 3,
    exclude_short: bool = True,
    family_level: bool = False,
) -> pd.DataFrame:
    """统一计算重复边：事件数达标且有两种对象或两个当地日期。"""
    if events is None or events.empty:
        return pd.DataFrame(columns=EDGE_COLUMNS)
    frame = events.copy()
    if "family" not in frame:
        frame["family"] = frame["layer"].map(family_for)
    if family_level:
        frame["layer"] = frame["family"]
        frame["sublayer"] = frame["family"]
    if exclude_short and "sublayer" in frame:
        frame = frame.loc[frame["sublayer"].astype(str).ne("short_text")]
    if frame.empty:
        return pd.DataFrame(columns=EDGE_COLUMNS)
    frame = frame.drop_duplicates("event_id")
    keys = ["layer", "family", "sublayer", "window_seconds", "source_did", "target_did"]
    if evidence is not None and not evidence.empty:
        evidence_frame = evidence
        evidence_id = "combined_event_id" if "combined_event_id" in evidence_frame else "event_id"
        if evidence_id in evidence_frame and "object_key" in evidence_frame:
            object_sets = {}
            # 文本对等代理对象与同一帖子对的规范对象同时出现时，只计后者。
            # 独立的规范对象（例如同一帖子含两条不同的链接）仍各自保留。
            pair_based = {"near_duplicate", "semantic", "hashtag_jaccard"}
            for event_id, block in evidence_frame.groupby(evidence_id, sort=False):
                layers = (
                    block["layer"].astype(str).to_numpy()
                    if "layer" in block else np.full(len(block), "", dtype=object)
                )
                if "family" in block:
                    families = block["family"].astype(str).to_numpy()
                else:
                    families = np.full(len(block), "unknown", dtype=object)
                canonical_keys = [
                    _repeat_object_key(family, layer, object_key, family_level=family_level)
                    for family, layer, object_key in zip(families, layers, block["object_key"].to_numpy())
                ]
                if {"layer", "post_a", "post_b"} <= set(block.columns):
                    primary = ~np.isin(layers, list(pair_based))
                    primary &= np.array([object_key is not None for object_key in canonical_keys])
                    if primary.any() and not primary.all():
                        pairs = ["post_a", "post_b"]
                        canonical = pd.MultiIndex.from_frame(block.iloc[np.flatnonzero(primary)][pairs])
                        keep = primary | ~pd.MultiIndex.from_frame(block[pairs]).isin(canonical)
                    else:
                        keep = np.ones(len(block), dtype=bool)
                else:
                    keep = np.ones(len(block), dtype=bool)
                objects = set()
                for family, object_key, include in zip(families, canonical_keys, keep):
                    if not include or object_key is None:
                        continue
                    objects.add(f"{family}:{object_key}")
                object_sets[str(event_id)] = objects
            frame["_object_namespace"] = frame["event_id"].map(lambda event_id: object_sets.get(str(event_id)))
            frame["_object_namespace"] = [
                values if values is not None else {f"{family}:{obj}"}
                for values, family, obj in zip(
                    frame["_object_namespace"], frame["family"], frame["object_key"]
                )
            ]
        else:
            frame["_object_namespace"] = frame["family"].astype(str) + ":" + frame["object_key"].astype(str)
    else:
        frame["_object_namespace"] = frame["family"].astype(str) + ":" + frame["object_key"].astype(str)
    out = frame.groupby(keys, dropna=False, sort=True).agg(
        event_count=("event_id", "nunique"),
        active_days=("local_date", "nunique"),
        median_time_gap=("time_gap_seconds", "median"),
    ).reset_index()
    object_rows = frame[[*keys, "_object_namespace"]].explode("_object_namespace")
    object_counts = object_rows.groupby(keys, dropna=False, sort=True)["_object_namespace"].nunique().rename("distinct_objects")
    out = out.merge(object_counts.reset_index(), on=keys, how="left", validate="one_to_one")
    out["passes_repeat_rule"] = out["event_count"].ge(int(min_repeat_events)) & (
        out["distinct_objects"].ge(2) | out["active_days"].ge(2)
    )
    return out.reindex(columns=EDGE_COLUMNS)


def _event_evidence_sets(evidence: pd.DataFrame) -> dict[str, set[tuple[str, str]]]:
    if evidence is None or evidence.empty:
        return defaultdict(set)
    return {
        str(event_id): {
            canonical_post_pair(row.post_a, row.post_b)
            for row in group.itertuples(index=False)
        }
        for event_id, group in evidence.groupby("event_id", sort=False)
    }


def combine_events(
    events: pd.DataFrame,
    evidence: pd.DataFrame,
    *,
    timezone: str = "America/New_York",
    phases: Mapping[str, Iterable[str]] | None = None,
    id_namespace: tuple[str, ...] = ("combined",),
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """从单层事件构建保守综合事件并保留跨层证据。

    只有同账号对、锚点差不超过窗口且共享命名对象或帖子对时才合并；窗口
    使用最早事件锚点固定，不因后续事件无限延长。不同对象的同分钟传播不会
    因账号对相同而自动合并。``id_namespace`` 用于让家族内事件与普通综合
    事件使用不同的稳定主键命名空间。
    """
    if events is None or events.empty:
        columns = [*EVENT_COLUMNS, "layers", "families", "layer_count", "family_count"]
        return pd.DataFrame(columns=columns), _empty_members(), pd.DataFrame(columns=[
            "combined_event_id", "source_event_id", "layer", "family", "sublayer",
            "event_id", "object_key", "post_a", "post_b", "score",
        ])
    frame = events.copy()
    if "family" not in frame:
        frame["family"] = frame["layer"].map(family_for)
    frame["event_anchor_utc"] = pd.to_datetime(
        frame.get("event_anchor_utc", frame["event_end_utc"]), utc=True, errors="coerce"
    )
    frame["event_end_utc"] = frame["event_anchor_utc"]
    frame = frame.dropna(subset=["event_anchor_utc"])
    evidence_sets = _event_evidence_sets(evidence)
    event_groups: list[dict] = []
    mapping: dict[str, str] = {}
    combined_sources: dict[str, list[str]] = {}
    keys = ["window_seconds", "source_did", "target_did"]
    for grouping, group in frame.groupby(keys, sort=True, dropna=False):
        entries: list[dict] = []
        active_indices: list[int] = []
        retired_indices: set[int] = set()
        for row in group.sort_values(["event_anchor_utc", "event_id"], kind="mergesort").to_dict("records"):
            event_id = str(row["event_id"])
            anchor = _as_utc(row["event_anchor_utc"])
            window = int(row["window_seconds"])
            row_object = (str(row["family"]), str(row["object_key"]))
            row_pairs = evidence_sets.get(event_id, set())
            active_indices = [
                index for index in active_indices
                if index not in retired_indices
                and (anchor - entries[index]["anchor"]).total_seconds() <= window
            ]
            matches = []
            for index in active_indices:
                entry = entries[index]
                if (anchor - entry["anchor"]).total_seconds() > window:
                    continue
                shared_object = row_object in entry["objects"]
                shared_pair = bool(row_pairs & entry["pairs"])
                if shared_object or shared_pair:
                    matches.append(index)
            merge_anchors = [anchor, *(entries[index]["anchor"] for index in matches)]
            earliest_match = min(merge_anchors)
            # 输入按锚点排序，active_indices 已排除早于当前窗口的组；此检查明确
            # 保证多组归并不会把固定窗口延长到最早锚点之后。
            within_fixed_window = all(
                (candidate - earliest_match).total_seconds() <= window
                for candidate in merge_anchors
            )
            if matches and within_fixed_window:
                # 新事件同时命中多个组时，把所有组归并到最早锚点，避免一条帖子对
                # 被两个综合事件重复计数。锚点窗口始终从最早来源事件开始计算。
                survivor_index = min(matches, key=lambda index: (entries[index]["anchor"], index))
                entry = entries[survivor_index]
                for index in matches:
                    if index == survivor_index:
                        continue
                    other = entries[index]
                    entry["first"] = min(entry["first"], other["first"])
                    entry["last"] = max(entry["last"], other["last"])
                    entry["objects"].update(other["objects"])
                    entry["pairs"].update(other["pairs"])
                    entry["events"].extend(other["events"])
                    entry["source_ids"].extend(other["source_ids"])
                    retired_indices.add(index)
                    other["objects"].clear()
                    other["pairs"].clear()
                    other["events"].clear()
                    other["source_ids"].clear()
                active_indices = [
                    index for index in active_indices
                    if index == survivor_index or index not in retired_indices
                ]
            else:
                entry = {
                    "anchor": anchor, "first": anchor, "last": anchor,
                    "objects": set(), "pairs": set(), "events": [], "source_ids": [],
                }
                entries.append(entry)
                active_indices.append(len(entries) - 1)
            entry["first"] = min(entry["first"], _as_utc(row["event_start_utc"]))
            entry["last"] = max(entry["last"], _as_utc(row.get("event_last_evidence_utc", row["event_end_utc"])))
            entry["objects"].add(row_object)
            entry["pairs"].update(row_pairs)
            entry["events"].append(row)
            entry["source_ids"].append(event_id)
        for index, entry in enumerate(entries):
            if index in retired_indices:
                continue
            source, target = str(grouping[1]), str(grouping[2])
            event_id = _event_id(
                (*id_namespace, *grouping, source, target), entry["anchor"], index
            )
            local_date, phase = _phase_for(entry["anchor"], timezone, phases)
            source_ids = list(entry["source_ids"])
            for source_id in source_ids:
                mapping[source_id] = event_id
            combined_sources[event_id] = source_ids
            pair_keys = set(entry["pairs"])
            gaps = pd.to_numeric(pd.Series([row.get("time_gap_seconds", np.nan) for row in entry["events"]]), errors="coerce")
            score_values = pd.to_numeric(pd.Series([row.get("score", np.nan) for row in entry["events"]]), errors="coerce")
            layers = sorted({str(row["layer"]) for row in entry["events"]})
            families = sorted({str(row["family"]) for row in entry["events"]})
            object_key = digest(sorted(f"{family}:{obj}" for family, obj in entry["objects"]))[:32]
            event_groups.append({
                "layer": "combined", "family": "combined", "sublayer": "shared_post_evidence",
                "window_seconds": int(grouping[0]), "event_id": event_id,
                "source_did": source, "target_did": target, "object_key": object_key,
                "event_start_utc": entry["first"], "event_anchor_utc": entry["anchor"],
                "event_end_utc": entry["anchor"], "event_last_evidence_utc": entry["last"],
                "time_gap_seconds": float(gaps.min()) if not gaps.dropna().empty else np.nan,
                "pair_count": len(pair_keys), "score": score_values.max(),
                "local_date": local_date, "phase": phase,
                "layers": "|".join(layers), "families": "|".join(families),
                "layer_count": len(layers), "family_count": len(families),
            })
    combined = pd.DataFrame(event_groups, columns=[*EVENT_COLUMNS, "layers", "families", "layer_count", "family_count"])
    member_rows = []
    evidence_rows = []
    for row in combined.itertuples(index=False):
        source_ids = combined_sources.get(str(row.event_id), [])
        pair_keys = set()
        for source_id in source_ids:
            pair_keys.update(evidence_sets.get(source_id, set()))
        for a, b in sorted(pair_keys):
            member_rows.extend([
                {"event_id": row.event_id, "post_uri": a, "role": "a"},
                {"event_id": row.event_id, "post_uri": b, "role": "b"},
            ])
    if evidence is not None and not evidence.empty:
        for source_row in evidence.to_dict("records"):
            combined_id = mapping.get(str(source_row["event_id"]))
            if combined_id is None:
                continue
            evidence_rows.append({
                "combined_event_id": combined_id,
                "event_id": combined_id,
                "source_event_id": str(source_row["event_id"]),
                **{
                    key: value for key, value in source_row.items()
                    if key not in {"event_id", "combined_event_id", "source_event_id"}
                },
            })
    members = pd.DataFrame(member_rows, columns=MEMBER_COLUMNS).drop_duplicates()
    combined_evidence = pd.DataFrame(
        evidence_rows,
        columns=["combined_event_id", "event_id", "source_event_id", "layer", "family", "sublayer", "object_key", "post_a", "post_b", "score"],
    ).drop_duplicates()
    return combined, members, combined_evidence


def family_edge_summary(
    events: pd.DataFrame,
    evidence: pd.DataFrame,
    *,
    min_repeat_events: int = 3,
    timezone: str = "America/New_York",
    phases: Mapping[str, Iterable[str]] | None = None,
) -> pd.DataFrame:
    """先在一级家族内去重事件，再应用重复边门槛。"""
    if events is None or events.empty:
        return pd.DataFrame(columns=EDGE_COLUMNS)
    frame = events.copy()
    frame["family"] = frame.get("family", frame["layer"].map(family_for))
    # 家族内复用综合事件规则，但不跨家族合并。
    collapsed_parts = []
    for family, group in frame.groupby("family", sort=True, dropna=False):
        group_evidence = evidence.loc[evidence["event_id"].isin(group["event_id"])] if evidence is not None else _empty_evidence()
        collapsed, _, collapsed_evidence = combine_events(
            group, group_evidence, timezone=timezone, phases=phases,
            id_namespace=("family", str(family)),
        )
        if collapsed.empty:
            continue
        collapsed["layer"] = str(family)
        collapsed["family"] = str(family)
        collapsed["sublayer"] = str(family)
        collapsed_parts.append((collapsed, collapsed_evidence))
    if not collapsed_parts:
        return pd.DataFrame(columns=EDGE_COLUMNS)
    collapsed = pd.concat([part[0] for part in collapsed_parts], ignore_index=True)
    collapsed_evidence = pd.concat([part[1] for part in collapsed_parts], ignore_index=True)
    return repeat_edge_summary(
        collapsed, evidence=collapsed_evidence,
        min_repeat_events=min_repeat_events, family_level=True,
    )


if njit is not None:
    @njit(cache=False)
    def _fixed_anchor_totals_numba(source_ids, target_ids, object_ids, anchor_ns, local_days, window_ns, minimum_events):
        t1 = 0
        t2 = 0
        n = len(source_ids)
        i = 0
        days_seen = np.empty(n, dtype=np.int64)
        while i < n:
            pair_source = source_ids[i]
            pair_target = target_ids[i]
            j = i
            pair_events = 0
            object_count = 0
            day_count = 0
            while j < n and source_ids[j] == pair_source and target_ids[j] == pair_target:
                object_id = object_ids[j]
                object_count += 1
                object_start = j
                while j < n and source_ids[j] == pair_source and target_ids[j] == pair_target and object_ids[j] == object_id:
                    j += 1
                anchor = np.iinfo(np.int64).min
                for index in range(object_start, j):
                    current = anchor_ns[index]
                    if anchor == np.iinfo(np.int64).min or current - anchor > window_ns:
                        pair_events += 1
                        anchor = current
                        day = local_days[index]
                        present = False
                        for old_day in range(day_count):
                            if days_seen[old_day] == day:
                                present = True
                                break
                        if not present:
                            days_seen[day_count] = day
                            day_count += 1
            if pair_events >= minimum_events and (object_count >= 2 or day_count >= 2):
                t1 += 1
                t2 += pair_events
            i = j
        return t1, t2


def fixed_anchor_totals(
    source_ids: np.ndarray,
    target_ids: np.ndarray,
    object_ids: np.ndarray,
    anchor_ns: np.ndarray,
    local_days: np.ndarray,
    window_ns: int,
    minimum_events: int,
) -> tuple[int, int]:
    """从候选数组按对象固定锚点计算 T1/T2，供05置换复用。

    输入应先按 source、target、object、anchor、稳定候选键排序；同一对象内
    的候选不会因后续配对把事件窗口延长。
    """
    if len(source_ids) == 0:
        return 0, 0
    if njit is not None:
        return tuple(int(value) for value in _fixed_anchor_totals_numba(
            np.asarray(source_ids, dtype=np.int64), np.asarray(target_ids, dtype=np.int64),
            np.asarray(object_ids, dtype=np.int64), np.asarray(anchor_ns, dtype=np.int64),
            np.asarray(local_days, dtype=np.int64), int(window_ns), int(minimum_events),
        ))
    t1 = t2 = 0
    i = 0
    n = len(source_ids)
    while i < n:
        pair_source, pair_target = source_ids[i], target_ids[i]
        j = i
        pair_events = 0
        objects: set = set()
        days: set = set()
        while j < n and source_ids[j] == pair_source and target_ids[j] == pair_target:
            object_id = object_ids[j]
            objects.add(object_id)
            object_start = j
            while j < n and source_ids[j] == pair_source and target_ids[j] == pair_target and object_ids[j] == object_id:
                j += 1
            anchor = None
            for index in range(object_start, j):
                current = int(anchor_ns[index])
                if anchor is None or current - anchor > int(window_ns):
                    pair_events += 1
                    anchor = current
                    days.add(local_days[index].item() if hasattr(local_days[index], "item") else local_days[index])
        if pair_events >= int(minimum_events) and (len(objects) >= 2 or len(days) >= 2):
            t1 += 1
            t2 += pair_events
        i = j
    return int(t1), int(t2)


def write_partitioned_dataset(
    frames: Iterable[pd.DataFrame],
    path: str | Path,
    *,
    key: object,
    chunk_prefix: str = "part",
) -> tuple[Path, int]:
    """把候选分批原子写成 Parquet dataset，并登记可恢复 checkpoint。"""
    root = Path(path)
    root.mkdir(parents=True, exist_ok=True)
    checkpoint = root / "_checkpoint.json"
    key_hash = digest(key)
    if checkpoint.is_file():
        try:
            saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        if saved.get("status") == "complete" and digest(saved.get("key")) == key_hash:
            valid = True
            total = 0
            for item in saved.get("partitions", []):
                target = root / str(item.get("path", ""))
                if not target.is_file() or sha256(target.read_bytes()).hexdigest() != item.get("sha256"):
                    valid = False
                    break
                total += int(item.get("rows", 0))
            if valid:
                return root, total
    # 只有该 dataset 自己登记的分区会被清理，用户原始数据不在此路径内。
    for target in root.glob(f"{chunk_prefix}-*.parquet"):
        target.unlink(missing_ok=True)
    completed = []
    rows_total = 0
    for index, frame in enumerate(frames):
        if frame is None or frame.empty:
            continue
        target = root / f"{chunk_prefix}-{index:06d}.parquet"
        atomic_write(target, lambda temp, data=frame: data.to_parquet(temp, index=False))
        identity = {"path": target.name, "rows": int(len(frame)), "sha256": sha256(target.read_bytes()).hexdigest()}
        completed.append(identity)
        rows_total += len(frame)
        atomic_json(checkpoint, {
            "status": "partial", "key": key, "key_sha256": key_hash,
            "rows": rows_total, "partitions": completed,
        })
    atomic_json(checkpoint, {
        "status": "complete", "key": key, "key_sha256": key_hash,
        "rows": rows_total, "partitions": completed,
    })
    return root, rows_total

