"""跨 Notebook 共用的目录、产物记录和向量缓存。实验方法位于各 Notebook。"""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from functools import lru_cache
from hashlib import file_digest, sha256
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter
import json
import os
import random
import re
import tempfile

import numpy as np
import pandas as pd


def digest(value):
    """用稳定 JSON 表示计算配置与输入键的哈希。"""
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


@lru_cache(maxsize=8192)
def _checksum(path, size, mtime):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def fingerprint(path):
    path = Path(path)
    if path.is_dir():
        parts = {part.relative_to(path).as_posix():fingerprint(part)
                 for part in sorted(path.rglob("*.parquet"))}
        if not parts:
            raise FileNotFoundError(f"数据集没有 Parquet 分区：{path}")
        return {"bytes":sum(part["bytes"] for part in parts.values()),"sha256":digest(parts),"partitions":len(parts)}
    stat = path.stat()
    return {"bytes": stat.st_size, "sha256": _checksum(path, stat.st_size, stat.st_mtime_ns)}


def matches_fingerprint(path,identity):
    try:
        return fingerprint(path)==identity
    except OSError:
        return False


def atomic_write(path, writer):
    """在目标目录暂存，同一文件系统上用替换操作提交。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=path.suffix, dir=path.parent)
    os.close(fd)
    temporary = Path(name)
    try:
        writer(temporary)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def atomic_json(path, value):
    return atomic_write(path, lambda temp: temp.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n",
        encoding="utf-8",
    ))


def csv_safe_frame(frame):
    """与普通表和流式证据表共用的 CSV 公式转义。"""
    safe = frame.copy()
    for col in safe.select_dtypes(include=["object", "string"]).columns:
        safe[col] = safe[col].map(
            lambda val: "'" + val if isinstance(val, str) and val.lstrip().startswith(("=", "+", "-", "@")) else val
        )
    return safe


def _json_ready(value):
    if isinstance(value, dict):
        return {str(k): _json_ready(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_ready(v) for v in value]
    if isinstance(value, np.generic):
        return _json_ready(value.item())
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def find_root(start=None):
    """从启动目录向上查找项目，不修改当前工作目录。"""
    start = Path.cwd() if start is None else Path(start).resolve()
    for path in (start, *start.parents):
        if (path / "configs/experiment.json").is_file() and (path / "notebooks").is_dir():
            return path
    raise FileNotFoundError("未找到项目。请从项目根目录或 notebooks/ 启动。")


def select_device(device="auto"):
    import torch
    available = {"cpu": True, "cuda": torch.cuda.is_available(), "mps": torch.backends.mps.is_available()}
    if device == "auto":
        return next(name for name in ("cuda", "mps", "cpu") if available[name])
    if device not in available:
        raise ValueError(f"未知计算设备 {device!r}，可选 auto、cpu、cuda、mps。")
    if not available[device]:
        print(f"{device} 不可用，使用 CPU。")
        return "cpu"
    return device



_SCOPE_KEYS = (
    "schema_version", "run_mode", "seed", "debug_max_rows", "study_timezone",
    "study_start_utc", "study_end_utc", "phases", "raw_posts_path", "post_fields",
    "analysis_scope", "text_view_version",
)
_MODULE_PREFIX = {
    "01": ("relevance_", "language_", "inference_max_tokens", "cache_version"),
    "03": ("account_", "anomaly_", "lexical_", "feature_", "memory_min_intervals", "sensitivity_seeds"),
    "04": ("coordination_", "time_windows_", "main_window_", "min_repeat_", "repeat_",
           "lexical_", "semantic_", "hashtag_", "embedding_", "cache_version"),
    "05": ("permutation_", "matching_", "time_scope_", "time_windows_", "main_window_",
           "min_repeat_", "repeat_", "lexical_", "semantic_", "holdout_", "independent_holdout_", "hashtag_"),
    "06": ("network_", "community_", "betweenness_", "pagerank_", "main_window_", "sensitivity_seeds"),
    "07": ("topic_", "embedding_", "stopwords", "main_window_", "cache_version"),
    "08": ("sentiment_", "inference_max_tokens", "main_window_", "cache_version"),
    "09": ("stance_", "inference_max_tokens", "main_window_", "cache_version"),
    "10": ("peak_", "transition_", "engagement_", "community_", "main_window_", "min_repeat_"),
    "11": ("main_window_", "min_repeat_", "case_"),
}
_ALGORITHMS = {
    "01": ("preprocessing",), "04": ("coordination",), "05": ("coordination","randomization"),
    "06": ("coordination",), "10": ("coordination",), "11": ("coordination","randomization"),
}


def coordination_post_uris(ctx):
    """按主窗口返回候选和重复边成员的不同帖子键，用磁盘连接代替全量桥表加载。"""
    import duckdb
    names = ("coordination_combined_event_posts.parquet", "coordination_combined_events.parquet",
             "coordination_combined_edges.parquet")
    paths = [ctx.checked_output(ctx.processed/name,"04",optional=True) for name in names]
    if any(path is None for path in paths):
        return None
    window = ctx.cfg["main_window_seconds"]
    with duckdb.connect() as db:
        rows = db.execute("""
            SELECT p.post_uri, bool_or(COALESCE(f.passes_repeat_rule, false)) AS repeat_member
            FROM read_parquet(?) p
            JOIN read_parquet(?) e USING (window_seconds, event_id)
            LEFT JOIN read_parquet(?) f USING (window_seconds, source_did, target_did)
            WHERE p.window_seconds = ?
            GROUP BY p.post_uri
        """, [*map(str,paths),window]).fetchall()
    return {"candidate": {uri for uri,_ in rows}, "repeat": {uri for uri,repeat in rows if repeat}}


def validate_config(cfg):
    """在覆盖生效后校验时间、研究范围与会改变结果的主要参数。"""
    required = {*_SCOPE_KEYS, "algorithm_version", "cache_version", "time_windows_seconds",
                "main_window_seconds", "repeat_sensitivity", "min_repeat_events", "lexical_similarity",
                "semantic_similarity", "lexical_sensitivity", "semantic_sensitivity", "hashtag_jaccard",
                "coordination_memory_fraction", "stance_targets", "stance_aliases", "stance_hypotheses",
                "inference_max_tokens", "embedding_model", "embedding_revision", "stopwords"}
    missing = sorted(required.difference(cfg))
    if missing:
        raise ValueError(f"实验配置缺少字段：{', '.join(missing)}")
    if cfg["run_mode"] not in {"full", "debug"}:
        raise ValueError("run_mode 必须为 full 或 debug。")
    if cfg.get("permutation_run_mode") not in {"full","debug","skip"}:
        raise ValueError("permutation_run_mode 必须为 full、debug 或 skip。")
    if cfg["analysis_scope"] not in {"all_study_valid", "automatic_relevant"}:
        raise ValueError("analysis_scope 必须为 all_study_valid 或 automatic_relevant。")
    if cfg.get("relevance_method") not in {"rules","nli"}:
        raise ValueError("relevance_method 必须为 rules 或 nli。")
    def positive(value):
        return type(value) is int and value > 0
    def probability(value):
        return type(value) in (int,float) and 0 <= value <= 1
    windows = cfg["time_windows_seconds"]
    if not windows or not all(map(positive,windows)) or len(windows)!=len(set(windows)) or cfg["main_window_seconds"] not in windows:
        raise ValueError("time_windows_seconds 必须为互异的正整数；main_window_seconds 须在其中。")
    for key in ("schema_version","cache_version","debug_max_rows","main_window_seconds","min_repeat_events",
                "account_min_posts","permutation_n","permutation_debug_n","coordination_min_words","coordination_min_chars",
                "coordination_block_size","coordination_partition_size","coordination_pair_buckets",
                "memory_min_intervals","account_entropy_min_posts","embedding_batch_size","embedding_shard_size",
                "inference_batch_size","inference_shard_size","inference_max_tokens","language_min_chars",
                "network_centrality_cap","betweenness_sample","topic_min_cluster_size","topic_min_samples","topic_min_df",
                "peak_rolling_minutes","peak_sensitivity_minutes","peak_min_posts","peak_min_events",
                "community_transition_min_overlap","engagement_bootstrap_n"):
        if not positive(cfg.get(key)):
            raise ValueError(f"{key} 缺失或不是正整数。")
    if cfg.get("topic_fit_unique_texts") is not None and not positive(cfg["topic_fit_unique_texts"]):
        raise ValueError("topic_fit_unique_texts 必须是正整数或 null（全量训练）。")
    for key in ("repeat_sensitivity","account_min_posts_sensitivity"):
        if not isinstance(cfg.get(key),list) or not all(map(positive,cfg[key])):
            raise ValueError(f"{key} 必须为正整数列表。")
    for key in ("lexical_similarity","semantic_similarity","hashtag_jaccard","anomaly_top_fraction",
                "relevance_min_score","relevance_min_margin","language_min_confidence","sentiment_min_confidence","stance_min_score",
                "stance_min_margin","stance_relevance_min_score","transition_jaccard","pagerank_alpha",
                "feature_missing_limit","feature_correlation_limit"):
        if not probability(cfg.get(key)):
            raise ValueError(f"{key} 缺失或不在 [0,1]。")
    for key in ("lexical_sensitivity","semantic_sensitivity","anomaly_fraction_sensitivity","transition_sensitivity"):
        if not isinstance(cfg.get(key),list) or not all(map(probability,cfg[key])) or len(set(cfg[key]))!=len(cfg[key]):
            raise ValueError(f"{key} 必须为互异的 [0,1] 概率值。")
    if not 0 < cfg["coordination_memory_fraction"] <= 0.8:
        raise ValueError("coordination_memory_fraction 必须大于 0 且不超过 0.8。")
    versions = cfg["algorithm_version"]
    if not all(isinstance(versions.get(k),str) and versions[k] for k in ("preprocessing","coordination","randomization")):
        raise ValueError("algorithm_version 缺少预处理、协同或随机化版本。")
    if len(cfg["post_fields"])!=44 or len(set(cfg["post_fields"]))!=44:
        raise ValueError("post_fields 必须保留原始 44 项且不得重复。")
    targets = cfg["stance_targets"]
    if not targets or len(set(targets))!=len(targets) or any(
        not isinstance(t,str) or not t.strip() or not cfg["stance_aliases"].get(t)
        or any(not isinstance(a,str) or not a.strip() for a in cfg["stance_aliases"][t]) for t in targets
    ):
        raise ValueError("stance_targets 和 stance_aliases 必须列出互异的非空目标与别名。")
    if set(cfg["stance_hypotheses"])!={"support","oppose","unclear"} or any(
        not isinstance(v,str) or "{target}" not in v or not v.format(target="X").strip()
        for v in cfg["stance_hypotheses"].values()
    ):
        raise ValueError("stance_hypotheses 每个假设须含 {target}。")
    start,end = (pd.Timestamp(cfg[k]) for k in ("study_start_utc","study_end_utc"))
    if start.tzinfo is None or end.tzinfo is None or start>=end:
        raise ValueError("研究起止时间须带时区，且为递增的半开区间。")
    zone = ZoneInfo(cfg["study_timezone"])
    expected = start.tz_convert(zone)
    if expected!=expected.normalize():
        raise ValueError("研究起点须为当地自然日零点。")
    for _,(a,b) in sorted(cfg["phases"].items(),key=lambda item:item[1][0]):
        a,b = date.fromisoformat(a),date.fromisoformat(b)
        if a>b or a!=expected.date():
            raise ValueError("phases 必须无间隙、互不重叠，并覆盖研究范围。")
        expected = pd.Timestamp(b+timedelta(days=1)).tz_localize(zone)
    if expected!=end:
        raise ValueError("phases 的最后一日与 study_end_utc 不一致。")
    if cfg.get("independent_holdout_enabled"):
        keys = ("holdout_discovery_start_local","holdout_discovery_end_local",
                "holdout_validation_start_local","holdout_validation_end_local")
        try:
            first,last,followup,stop = (date.fromisoformat(cfg[key]) for key in keys)
        except (KeyError,TypeError,ValueError) as exc:
            raise ValueError("独立时段验证需要四个 ISO 当地日期。") from exc
        study_first = start.tz_convert(zone).date()
        study_last = (end-pd.Timedelta(nanoseconds=1)).tz_convert(zone).date()
        if not study_first <= first <= last < followup <= stop <= study_last:
            raise ValueError("发现期和验证期须在研究期内，且依时间排列、互不重叠。")


@lru_cache(maxsize=160)
def _notebook_source_hash(path,size,mtime):
    content = json.loads(path.read_text(encoding="utf-8"))
    return digest(["".join(cell.get("source",[])) for cell in content["cells"] if cell.get("cell_type")=="code"])


def _source_hash(root,number):
    paths = sorted((root/"notebooks").glob(f"{number}_*.ipynb"))
    if len(paths)!=1:
        raise FileNotFoundError(f"Notebook {number} 的源码路径应唯一。")
    p = paths[0]
    stat = p.stat()
    common = {"experiment_support.py":fingerprint(root/"experiment_support.py")}
    if number in {"04","05","06","10","11"} and (root/"coordination_rules.py").is_file():
        common["coordination_rules.py"] = fingerprint(root/"coordination_rules.py")
    return {"notebook":_notebook_source_hash(p,stat.st_size,stat.st_mtime_ns),"common":common}

class Experiment:
    """管理一个模块的读写合同。文件写完后才将状态更新为 complete。"""

    def __init__(self, number, root=None, overrides=None):
        self.root = find_root(root)
        self.number = str(number).zfill(2)
        self.config_path = self.root / "configs/experiment.json"
        self.cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.cfg.update(overrides or {})
        validate_config(self.cfg)
        mode = self.cfg["run_mode"]
        suffix = "debug" if mode == "debug" else ""
        self.processed = self.root / "data/processed" / suffix
        self.cache = self.root / "data/cache" / suffix
        output = self.root / "outputs" / suffix
        self.tables, self.figures, self.models, self.networks = (
            output / d / self.number for d in ("tables", "figures", "models", "networks")
        )
        self.logs = output / "logs"
        self.report = self.root / "report" / suffix
        for path in (self.processed, self.cache, self.tables, self.figures, self.models, self.networks, self.logs, self.report):
            path.mkdir(parents=True, exist_ok=True)
        self.manifest = self.logs / f"{self.number}_manifest.json"
        self.inputs, self.outputs, self.upstream, self.optional_missing = {}, {}, {}, []
        self.optional_waiting, self._resolved_models, self._runtime_models = {}, {}, {}
        self._forced_keys = set()
        self.source_hash = _source_hash(self.root,self.number)
        self.started = datetime.now(timezone.utc).isoformat()
        self.timer = perf_counter()
        self.settings = {k: v for k, v in self.cfg.items() if k != "force_recompute"}
        self.scope_sha256 = digest({k:self.cfg[k] for k in _SCOPE_KEYS})
        random.seed(self.cfg["seed"])
        np.random.seed(self.cfg["seed"])
        self._manifest("running")

    def _relative(self, path):
        return Path(path).resolve().relative_to(self.root).as_posix()

    def input(self, path):
        path = self.root / Path(path)
        if not path.exists():
            raise FileNotFoundError(path)
        resolved = path.resolve()
        key = self._relative(resolved) if resolved.is_relative_to(self.root) else str(resolved)
        self.inputs[key] = fingerprint(resolved)
        return path

    def record(self, path):
        path = Path(path)
        self.outputs[self._relative(path)] = fingerprint(path)
        return path

    def _module_settings(self,number):
        prefix = _MODULE_PREFIX.get(number,())
        relevant = {k:v for k,v in self.settings.items() if k.startswith(prefix)}
        for name in _ALGORITHMS.get(number,()):
            relevant[f"algorithm:{name}"] = self.cfg["algorithm_version"][name]
        return relevant

    def _manifest_path(self,number):
        return self.logs/f"{str(number).zfill(2)}_manifest.json"

    def _valid_manifest(self,number,seen):
        if number in seen:
            return None,"前置关系存在循环"
        path = self._manifest_path(number)
        if not path.is_file():
            return None,"无新版运行记录"
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            if item.get("status")!="complete":
                return None,f"运行状态 {item.get('status','unknown')}"
            if (item.get("scope_sha256")!=self.scope_sha256 or
                    item.get("module_settings")!=self._module_settings(number) or
                    item.get("source")!=_source_hash(self.root,number)):
                return None,"研究口径、模块参数或源码已变化"
            for rel,identity in {**item["inputs"],**item["upstream"]}.items():
                dependency = self.root/rel
                if not matches_fingerprint(dependency,identity):
                    return None,f"产物已变化：{rel}"
                if rel in item["upstream"]:
                    upstream = dependency.name.split("_",1)[0]
                    valid,reason = self._valid_manifest(upstream,seen|{number})
                    if valid is None:
                        return None,f"上游 {upstream}：{reason}"
            for rel,producer in item.get("optional_waiting",{}).items():
                candidate = self.root/rel
                if producer not in seen and candidate.exists():
                    available,_ = self._valid_manifest(producer,seen|{number})
                    if available and matches_fingerprint(candidate,available["outputs"].get(rel)):
                        return None,f"此前缺失的可选产物已完成，请刷新关联统计：{candidate.name}"
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return None,f"无法验证运行记录：{type(exc).__name__}"
        return item,""

    def producer_status(self,number):
        number = str(number).zfill(2)
        return self._valid_manifest(number,set())

    def _producer(self,number,optional):
        item,reason = self.producer_status(number)
        if item is None:
            message = f"Notebook {number}：{reason}"
            if optional:
                if message not in self.optional_missing:
                    self.optional_missing.append(message)
                    print(message)
                return None
            raise ValueError(f"{message}。请先运行或更新该模块。")
        path = self._manifest_path(number)
        self.upstream[self._relative(path)] = fingerprint(path)
        return item

    def checked_output(self, path, producer, optional=False):
        path = Path(path)
        producer = str(producer).zfill(2)
        manifest = self._producer(producer, optional)
        if manifest is None:
            if optional:
                self.optional_waiting[self._relative(path)] = producer
            return None
        identity = manifest.get("outputs", {}).get(self._relative(path))
        if not matches_fingerprint(path,identity):
            if optional:
                self.optional_waiting[self._relative(path)] = producer
                self.optional_missing.append(f"{path.name}: 文件缺失或哈希不一致")
                return None
            raise FileNotFoundError(f"{path.name} 缺失或与 Notebook {producer} 的记录不符。")
        return self.input(path)

    def read(self,filename,producer,optional=False,columns=None,filters=None):
        path = self.checked_output(self.processed / filename, producer, optional)
        return pd.read_parquet(path,columns=columns,filters=filters) if path is not None else None

    def parquet_batches(self,filename,producer,columns=None,filters=None,batch_size=65536,optional=False):
        """逐批读取单一 Parquet 或分区目录。filters 是 PyArrow dataset 表达式。"""
        import pyarrow.dataset as ds
        path = self.checked_output(self.processed/filename,producer,optional)
        if path is not None:
            dataset = ds.dataset(path,format="parquet")
            for batch in dataset.to_batches(columns=columns,filter=filters,batch_size=batch_size):
                yield batch.to_pandas()

    def force_cache_once(self,key,shared=False):
        """仅当前运行、当前模块可发起一次显式重算，共享缓存需指定模块。"""
        target = self.cfg.get("force_recompute_module")
        force = self.cfg["force_recompute"] and (str(target).zfill(2)==self.number if target else not shared)
        if force and key not in self._forced_keys:
            self._forced_keys.add(key)
            return True
        return False

    def read_table(self, filename, producer, optional=False):
        path = self.checked_output(self.tables.parent / str(producer).zfill(2) / filename, producer, optional)
        if path is None:
            return None
        try:
            return pd.read_csv(path)
        except pd.errors.EmptyDataError:
            return pd.DataFrame()

    def parquet(self, frame, filename):
        path = self.processed / filename
        return self.record(atomic_write(path, lambda temp: frame.to_parquet(temp, index=False)))

    def table(self, frame, filename):
        """CSV 仅供展示，避免公式注入。机器连接使用 Parquet 的原始键。"""
        safe = csv_safe_frame(frame)
        path = self.tables / filename
        return self.record(atomic_write(path, lambda temp: safe.to_csv(temp, index=False, encoding="utf-8-sig")))

    def figure(self, fig, filename):
        return self.record(atomic_write(self.figures / filename, lambda temp: fig.savefig(temp, dpi=300, bbox_inches="tight")))

    def _manifest(self, status, counts=None, notes=None):
        libs = {}
        for name in ("numpy", "pandas", "pyarrow", "scikit-learn", "torch", "transformers", "bertopic", "igraph", "leidenalg"):
            try:
                libs[name] = version(name)
            except PackageNotFoundError:
                libs[name] = None
        return atomic_json(self.manifest, _json_ready({
            "notebook": self.number, "status": status, "run_mode": self.cfg["run_mode"],
            "started_at": self.started, "updated_at": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": round(perf_counter() - self.timer, 2), "versions": libs,
            "config_sha256": digest(self.settings), "scope_sha256": self.scope_sha256, "settings": self.settings,
            "source":self.source_hash, "module_settings":self._module_settings(self.number),
            "inputs": self.inputs, "outputs": self.outputs, "upstream": self.upstream,
            "optional_waiting":self.optional_waiting,
            "counts": counts or {}, "notes": notes or {}, "optional_missing": self.optional_missing,
        }))

    def finish(self, counts=None, notes=None, status="complete"):
        if status=="complete":
            for relative,identity in self.outputs.items():
                if fingerprint(self.root/relative)!=identity:
                    self._manifest("failed",counts,{"reason":f"提交前产物改变：{relative}"})
                    raise ValueError(f"提交前产物改变：{relative}")
        self._manifest(status,counts,notes)
        print(f"Notebook {self.number}：{status}")


class ModelUnavailable(RuntimeError):
    """模型资源或访问权限不足。程序与数据错误使用原始异常。"""


def _json_file(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError):
        return {}


def _with_model_resources(operation,model_id,revision):
    import httpx
    from huggingface_hub.errors import HfHubHTTPError, LocalEntryNotFoundError, OfflineModeIsEnabled
    try:
        return operation()
    except (HfHubHTTPError,LocalEntryNotFoundError,OfflineModeIsEnabled,httpx.TransportError,OSError) as exc:
        raise ModelUnavailable(f"无法取得 {model_id}@{revision}。检查本地快照、访问权限或下载开关。{type(exc).__name__}") from exc


def _resolve_model(ctx,model_id,revision):
    """在该配置首次解析时锁定 commit。离线时只读取已有本地快照或锁。"""
    from huggingface_hub import hf_hub_download
    key = (model_id,revision)
    if key in ctx._resolved_models:
        return ctx._resolved_models[key]
    lock = ctx.cache/"model_revisions"/f"{digest(key)}.json"
    resolved = _json_file(lock)
    commit = resolved.get("commit","")
    if not isinstance(commit,str) or not re.fullmatch("[a-f0-9]{40}",commit):
        def fetch():
            return hf_hub_download(model_id,"config.json",revision=revision,
                                   local_files_only=not ctx.cfg["allow_model_download"])
        commit = Path(_with_model_resources(fetch,model_id,revision)).parent.name
        if not re.fullmatch("[a-f0-9]{40}",commit):
            raise ValueError(f"{model_id} 未解析到可验证的模型 commit。")
        atomic_json(lock,{"model_id":model_id,"requested":revision,"commit":commit})
    ctx._resolved_models[key] = commit
    return commit


def _rows_sha(frame):
    h = sha256()
    for row in frame.itertuples(index=False,name=None):
        h.update(json.dumps(row,ensure_ascii=False,default=str,separators=(",",":")).encode())
        h.update(b"\n")
    return h.hexdigest()


def _verified(path,record,expected):
    return path.is_file() and all(record.get(k)==v for k,v in expected.items()) and record.get("artifact")==fingerprint(path)


def _shard_size(folder,requested,force):
    """已写分片延续原布局，批处理大小可独立调整。"""
    path = folder/"layout.json"
    value = _json_file(path).get("shard_size")
    if force or type(value) is not int or value<1:
        value = requested
        atomic_json(path,{"shard_size":value})
    return value


def _accelerator_error(exc,device):
    message = str(exc).lower()
    oom = "out of memory" in message or "mps backend out of memory" in message
    unsupported = (device in {"cuda","mps"} and
                   any(term in message for term in ("not implemented", "not supported on", "does not support",
                                                    "not available for", "no kernel image")))
    return oom,unsupported


def _fallback_batches(operation,model,device,batch_size,stage):
    """仅对明确的加速器资源/兼容错误降批次或改用 CPU。"""
    import torch
    while True:
        try:
            return operation(device,batch_size),device,batch_size
        except (RuntimeError,NotImplementedError) as exc:
            oom,unsupported = _accelerator_error(exc,device)
            if device=="cpu" or not (oom or unsupported):
                exc.add_note(stage)
                raise
        if device=="cuda":
            torch.cuda.empty_cache()
        elif device=="mps":
            torch.mps.empty_cache()
        if oom and batch_size>1:
            batch_size=max(1,batch_size//2)
            print(f"{stage} 缩小批次至 {batch_size}。")
        else:
            device="cpu"
            model.to(device)
            print(f"{stage} 改用 CPU。")


def _valid_vectors(array,rows,width=None):
    if (array.ndim!=2 or array.shape[0]!=rows or not array.shape[1] or array.dtype!=np.float32 or
            width is not None and array.shape[1]!=width):
        return False
    for start in range(0,rows,4096):
        part = array[start:start+4096]
        if not np.isfinite(part).all() or not np.allclose(np.linalg.norm(part,axis=1),1,atol=0.003,rtol=0):
            return False
    return True


def embeddings(ctx,text_index):
    """校验向量索引及内容，复用合法分片，损坏分片单独重建。"""
    index = text_index.loc[text_index["text_model"].fillna("").str.strip().ne(""),["text_id","text_model"]].copy()
    if index["text_id"].isna().any() or index["text_id"].duplicated().any():
        raise ValueError("向量输入的 text_id 必须非空且唯一。")
    index = index.sort_values("text_id").reset_index(drop=True)
    index["row"] = np.arange(len(index),dtype=np.int64)
    cfg = ctx.cfg
    model_id = cfg["embedding_model"]
    if index.empty:
        return index,np.empty((0,0),dtype=np.float32),{"model_id":model_id,"revision":None,"rows":0}
    revision = _resolve_model(ctx,model_id,cfg["embedding_revision"])
    info = {"model_id":model_id,"revision":revision,"rows":len(index),
            "input_sha256":_rows_sha(index[["text_id","text_model"]]),"view":cfg["text_view_version"],
            "cache_version":cfg["cache_version"],"precision":"normalized-float32",
            "sentence_transformers":version("sentence-transformers"),"transformers":version("transformers")}
    key = digest(info)
    folder = ctx.cache/"embeddings"/key
    final,manifest,index_path = folder/"vectors.npy",folder/"manifest.json",folder/"embedding_index.parquet"
    force = ctx.force_cache_once(key,shared=True)
    saved = _json_file(manifest)
    if not force and final.is_file() and index_path.is_file() and saved.get("identity")==info:
        if saved.get("vectors")==fingerprint(final) and saved.get("index")==fingerprint(index_path):
            try:
                matrix = np.load(final,mmap_mode="r",allow_pickle=False)
                stored_index = pd.read_parquet(index_path)
                aligned = (list(stored_index.columns)==["text_id","row"] and
                           np.array_equal(stored_index["text_id"].to_numpy(),index["text_id"].to_numpy()) and
                           np.array_equal(stored_index["row"].to_numpy(),index["row"].to_numpy()))
                if aligned and _valid_vectors(matrix,len(index),saved.get("dimension")):
                    for path in (manifest,index_path,final):
                        ctx.input(path)
                    return index,matrix,saved
            except (ValueError,OSError):
                pass

    from sentence_transformers import SentenceTransformer
    import torch

    size = _shard_size(folder,cfg["embedding_shard_size"],force)
    device = select_device(cfg["device"])
    batch_size = cfg["embedding_batch_size"]
    model,width = None,None
    shards = []
    for start in range(0,len(index),size):
        end = min(start+size,len(index))
        frame = index.iloc[start:end]
        path = folder/f"vectors_{start:09d}_{end:09d}.npy"
        sidecar = path.with_suffix(".json")
        expected = {"start":start,"end":end,"input_sha256":_rows_sha(frame[["text_id","text_model"]]),
                    "revision":revision,"dtype":"float32"}
        record = _json_file(sidecar)
        array = None
        if not force and _verified(path,record,expected):
            try:
                cached = np.load(path,mmap_mode="r",allow_pickle=False)
                if _valid_vectors(cached,end-start,record.get("dimension")) and (width is None or cached.shape[1]==width):
                    array = cached
            except (ValueError,OSError):
                array = None
        if array is None:
            if model is None:
                model = _with_model_resources(
                    lambda:SentenceTransformer(model_id,revision=revision,device="cpu",
                                               local_files_only=not cfg["allow_model_download"],trust_remote_code=False),
                    model_id,revision).eval()

            def encode(actual,amount):
                model.to(actual)
                with torch.inference_mode():
                    return model.encode(frame["text_model"].tolist(),batch_size=amount,normalize_embeddings=True,
                                        convert_to_numpy=True,show_progress_bar=False).astype(np.float32,copy=False)

            array,device,batch_size = _fallback_batches(encode,model,device,batch_size,f"向量分片 {start}:{end}")
            if not _valid_vectors(array,end-start,width):
                raise ValueError(f"向量分片 {start}:{end} 的维度、数值或归一化不符合合同。")
            atomic_write(path,lambda tmp:np.save(tmp,array,allow_pickle=False))
            record = {**expected,"dimension":array.shape[1],"device":device,"artifact":fingerprint(path)}
            atomic_json(sidecar,record)
        width = array.shape[1]
        shards.append((start,end,path,record))

    def assemble(path):
        matrix = np.lib.format.open_memmap(path,mode="w+",dtype=np.float32,shape=(len(index),width))
        for start,end,shard,_ in shards:
            matrix[start:end] = np.load(shard,mmap_mode="r",allow_pickle=False)
        matrix.flush()
        del matrix

    atomic_write(final,assemble)
    atomic_write(index_path,lambda tmp:index[["text_id","row"]].to_parquet(tmp,index=False))
    saved = {**info,"identity":info,"dimension":width,"requested_device":cfg["device"],
             "actual_devices":sorted({record["device"] for *_,record in shards}),
             "vectors":fingerprint(final),"index":fingerprint(index_path),
             "shards":[{"file":path.name,**record} for _,_,path,record in shards]}
    atomic_json(manifest,saved)
    for path in (manifest,index_path,final):
        ctx.input(path)
    return index,np.load(final,mmap_mode="r",allow_pickle=False),saved


_SCORE_COLUMNS = ["input_id","logits","probabilities","truncated","status"]


def _valid_scores(frame,identifiers,label_count):
    if (list(frame.columns)!=_SCORE_COLUMNS or frame["input_id"].tolist()!=list(identifiers)
            or not pd.api.types.is_bool_dtype(frame["truncated"]) or frame["truncated"].isna().any()
            or not frame["status"].eq("predicted").all()):
        return False
    try:
        logits,probs = (np.stack(frame[k].to_numpy()).astype(float) for k in ("logits","probabilities"))
    except (TypeError,ValueError):
        return False
    shape = (len(identifiers),label_count)
    return bool(logits.shape==shape and probs.shape==shape and np.isfinite(logits).all() and np.isfinite(probs).all()
                and (probs>=0).all() and (probs<=1).all() and np.allclose(probs.sum(axis=1),1,rtol=0,atol=1e-5))


def classification_batches(ctx,cache_name,model_id,revision,inputs,*,text_column="text",pair_column=None,stream=False):
    """消费有界推理输入。stream=True 返回逐分片迭代器和模型记录。"""
    if inputs.empty:
        return (iter(()) if stream else pd.DataFrame(columns=_SCORE_COLUMNS),
                {"model_id":model_id,"model_revision":None,"id2label":{},"inputs":0,"completed":0})
    keys = ["input_id",text_column]+([pair_column] if pair_column else [])
    data = inputs[keys].sort_values("input_id").reset_index(drop=True)
    if data.isna().any().any() or not data["input_id"].is_unique:
        raise ValueError("推理 input_id 必须唯一，模型文本和假设必须存在。")
    from transformers import AutoConfig,AutoModelForSequenceClassification,AutoTokenizer
    import torch

    cfg = ctx.cfg
    commit = _resolve_model(ctx,model_id,revision)
    args = dict(revision=commit,local_files_only=not cfg["allow_model_download"],trust_remote_code=False)
    resource = ctx.cache/"classification"/"models"/f"{digest([model_id,commit])}.json"
    package_version = version("transformers")
    details = _json_file(resource)
    token = None
    if details.get("transformers")!=package_version:
        conf = _with_model_resources(lambda:AutoConfig.from_pretrained(model_id,**args),model_id,commit)
        token = _with_model_resources(lambda:AutoTokenizer.from_pretrained(model_id,**args),model_id,commit)
        details = {"transformers":package_version,"id2label":conf.id2label,"tokenizer_limit":int(token.model_max_length)}
        atomic_json(resource,details)
    labels = {int(i):str(label) for i,label in details["id2label"].items()}
    if sorted(labels)!=list(range(len(labels))) or not labels or len(set(labels.values()))!=len(labels):
        raise ValueError(f"{model_id} 必须提供与 logits 索引一致的唯一标签。")
    limit = min(details["tokenizer_limit"],cfg["inference_max_tokens"])
    policy = "only_first" if pair_column else "single_longest"
    identity = {"model_id":model_id,"model_revision":commit,"labels":{str(i):label for i,label in labels.items()},
                "inputs":len(data),"input_sha256":_rows_sha(data),"truncation":policy,"max_length":limit,
                "cache_version":cfg["cache_version"],"precision":"float32","transformers":package_version}
    key = digest(identity)
    section = ctx.cache/"classification"/cache_name/key
    force = ctx.force_cache_once(key)
    size = _shard_size(section,cfg["inference_shard_size"],force)
    meta = {**identity,"id2label":labels,"requested_device":cfg["device"],"completed":0}
    manifest = section/"manifest.json"

    def pieces():
        device = select_device(cfg["device"])
        batch_size = cfg["inference_batch_size"]
        token_model = (model_id,commit,args["local_files_only"])
        runtime = ctx._runtime_models
        partitions = []
        for start in range(0,len(data),size):
            end = min(start+size,len(data))
            shard = data.iloc[start:end]
            path = section/f"{start:09d}_{end:09d}.parquet"
            sidecar = path.with_suffix(".json")
            expected = {"start":start,"end":end,"identity":key,"input_sha256":_rows_sha(shard)}
            record = _json_file(sidecar)
            result = None
            if not force and _verified(path,record,expected):
                try:
                    candidate = pd.read_parquet(path)
                    if _valid_scores(candidate,shard["input_id"],len(labels)):
                        result = candidate
                except (ValueError,OSError):
                    result = None
            if result is None:
                if token_model not in runtime:
                    runtime.clear()
                    tokenizer = token or _with_model_resources(
                        lambda:AutoTokenizer.from_pretrained(model_id,**args),model_id,commit)
                    model = _with_model_resources(
                        lambda:AutoModelForSequenceClassification.from_pretrained(model_id,**args),model_id,commit).eval()
                    runtime[token_model] = (tokenizer,model)
                tokenizer,model = runtime[token_model]

                def evaluate(actual,amount):
                    model.to(actual)
                    rows = []
                    for offset in range(0,len(shard),amount):
                        part = shard.iloc[offset:offset+amount]
                        text = part[text_column].tolist()
                        paired = part[pair_column].tolist() if pair_column else None
                        original = tokenizer(text,paired,truncation=False,verbose=False)["input_ids"]
                        encoded = tokenizer(text,paired,padding=True,truncation="only_first" if pair_column else True,
                                            max_length=limit,return_tensors="pt")
                        with torch.inference_mode():
                            out = model(**{name:value.to(actual) for name,value in encoded.items()}).logits.float()
                            logits,probs = out.cpu().numpy(),torch.softmax(out,dim=-1).cpu().numpy()
                        rows.extend((i,logit.tolist(),p.tolist(),len(raw)>limit,"predicted")
                                    for i,logit,p,raw in zip(part["input_id"],logits,probs,original))
                    return pd.DataFrame(rows,columns=_SCORE_COLUMNS)

                result,device,batch_size = _fallback_batches(evaluate,model,device,batch_size,f"{cache_name} 分片 {start}:{end}")
                if not _valid_scores(result,shard["input_id"],len(labels)):
                    raise ValueError(f"{cache_name} 分片 {start}:{end} 的概率、标签或记录数非法。")
                atomic_write(path,lambda tmp:result.to_parquet(tmp,index=False))
                record = {**expected,"device":device,"artifact":fingerprint(path)}
                atomic_json(sidecar,record)
            partitions.append({"file":path.name,**record})
            ctx.input(path)
            meta["completed"] += len(result)
            yield result
        meta["actual_devices"] = sorted({record["device"] for record in partitions})
        atomic_json(manifest,{**meta,"partitions":partitions,"status":"complete"})
        ctx.input(manifest)

    return (pieces(),meta) if stream else (pd.concat(pieces(),ignore_index=True),meta)
