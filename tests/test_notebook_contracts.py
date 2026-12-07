"""只运行小型本地夹具。不会执行 Notebook 单元、访问网络或读取研究数据。"""

import ast
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unicodedata
import unittest
from unittest.mock import patch

import igraph as ig
import duckdb
import networkx as nx
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import experiment_support as support
import coordination_rules as rules


@contextmanager
def mocked_module(name,value):
    old = sys.modules.get(name)
    sys.modules[name] = value
    try:
        yield
    finally:
        if old is None:
            sys.modules.pop(name,None)
        else:
            sys.modules[name] = old


def extracted(number, names, environment):
    """只提取显式列出的函数定义，不执行其所属单元。"""
    path = next((ROOT / "notebooks").glob(f"{number}_*.ipynb"))
    book = json.loads(path.read_text(encoding="utf-8"))
    nodes = []
    for cell in book["cells"]:
        if cell["cell_type"] == "code":
            nodes.extend(node for node in ast.parse("".join(cell["source"])).body
                         if isinstance(node, ast.FunctionDef) and node.name in names)
    assert {node.name for node in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), environment)
    return environment


class ManifestTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "configs").mkdir()
        (self.root / "notebooks").mkdir()
        shutil.copy(ROOT / "configs/experiment.json", self.root / "configs/experiment.json")
        shutil.copy(ROOT / "experiment_support.py", self.root / "experiment_support.py")
        for n in ("01", "03", "07"):
            self.book(n, "x = 1")

    def book(self, number, code, execution_count=None):
        (self.root / f"notebooks/{number}_fixture.ipynb").write_text(json.dumps(
            {"cells": [{"cell_type": "code", "source": code, "execution_count": execution_count, "outputs": []}]}
        ), encoding="utf-8")

    def ctx(self, n, **overrides):
        return support.Experiment(n, self.root, overrides)

    def test_config_and_root(self):
        cfg = json.loads((self.root / "configs/experiment.json").read_text())
        support.validate_config(cfg)
        with self.assertRaisesRegex(ValueError, "time_windows_seconds"):
            support.validate_config({**cfg, "time_windows_seconds": [60, 60]})
        current = Path.cwd()
        try:
            os.chdir(self.root / "notebooks")
            self.assertEqual(support.find_root(), self.root.resolve())
        finally:
            os.chdir(current)

    def test_coordination_changes_invalidate_outputs_without_removing_them(self):
        before_04 = ("01","02","03")
        from_04 = tuple(f"{i:02}" for i in range(4,12))
        for number in ("02","99",*from_04):
            self.book(number, "x = 1")
        shared = self.root / "coordination_rules.py"
        original = "# old coordination rules\n"
        shared.write_text(original, encoding="utf-8")
        preparation = self.ctx("01")
        preparation.parquet(pd.DataFrame({"post_uri":["fixture"]}),"posts.parquet")
        preparation.finish()
        for number in ("02","03"):
            downstream = self.ctx(number)
            downstream.read("posts.parquet","01")
            downstream.finish()
        producer = self.ctx("04")
        producer.read("posts.parquet","01")
        edge_file = producer.parquet(pd.DataFrame({"event_count": [3]}), "old_edges.parquet")
        producer.finish()
        for number in from_04[1:]:
            downstream = self.ctx(number)
            downstream.read("old_edges.parquet","04",optional=number in {"07","08","09","11"})
            downstream.finish()
        for number in (*before_04,*from_04):
            self.assertIsNotNone(producer.producer_status(number)[0],number)

        shared.write_text("# revised fixed-window and family event rules\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "源码已变化"):
            producer.read("old_edges.parquet", "04")
        for number in before_04:
            self.assertIsNotNone(producer.producer_status(number)[0],number)
        for number in from_04:
            self.assertIsNone(producer.producer_status(number)[0],number)

        shared.write_text(original, encoding="utf-8")
        for number in from_04:
            self.assertIsNotNone(producer.producer_status(number)[0],number)
        config_path = self.root / "configs/experiment.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["algorithm_version"]["coordination"] = "replacement"
        config_path.write_text(json.dumps(config),encoding="utf-8")
        version_changed = self.ctx("99")
        self.assertEqual(version_changed._module_settings("04")["algorithm:coordination"],"replacement")
        self.assertEqual(version_changed._module_settings("05")["algorithm:coordination"],"replacement")
        for number in before_04:
            self.assertIsNotNone(version_changed.producer_status(number)[0],number)
        for number in from_04:
            self.assertIsNone(version_changed.producer_status(number)[0],number)
        self.assertTrue(edge_file.exists())
        rebuilt = self.ctx("04")
        rebuilt.read("posts.parquet","01")
        rebuilt.parquet(pd.DataFrame({"event_count":[0]}),"old_edges.parquet")
        rebuilt.finish()
        for number in from_04[1:]:
            refreshed = self.ctx(number)
            edges = refreshed.read("old_edges.parquet","04",optional=number in {"07","08","09","11"})
            self.assertEqual(edges["event_count"].tolist(),[0],number)
            refreshed.finish()
            self.assertIsNotNone(refreshed.producer_status(number)[0],number)

    def test_incomplete_code_and_input_invalidation(self):
        upstream = self.ctx("01")
        path = self.root / "example.txt"
        path.write_text("first", encoding="utf-8")
        upstream.input(path)
        upstream.parquet(pd.DataFrame({"id": [1]}), "fixture.parquet")
        child = self.ctx("03")
        with self.assertRaisesRegex(ValueError, "running"):
            child.read("fixture.parquet", "01")
        upstream.finish()
        self.book("01", "x = 1", execution_count=42)
        self.assertEqual(child.read("fixture.parquet", "01")["id"].tolist(), [1])
        path.write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "产物已变化"):
            child.read("fixture.parquet", "01")
        path.write_text("first", encoding="utf-8")
        self.book("01", "x = 2")
        with self.assertRaisesRegex(ValueError, "源码已变化"):
            child.read("fixture.parquet", "01")

    def test_optional_later_present_and_debug_separation(self):
        topic = self.ctx("07")
        self.assertIsNone(topic.read("scores.parquet", "03", optional=True))
        topic.finish()
        scores = self.ctx("03")
        scores.parquet(pd.DataFrame({"id": [2]}), "scores.parquet")
        scores.finish()
        info, reason = scores.producer_status("07")
        self.assertIsNone(info)
        self.assertIn("请刷新关联统计", reason)
        debug = self.ctx("07", run_mode="debug")
        self.assertIsNone(debug.read("scores.parquet", "03", optional=True))
        self.assertNotEqual(debug.processed, topic.processed)

    def test_parquet_dataset(self):
        writer = self.ctx("01")
        parts = writer.processed / "fixture.parquet"
        for k in range(2):
            support.atomic_write(parts / f"{k}.parquet", lambda p: pd.DataFrame({"k":[k]}).to_parquet(p,index=False))
        writer.record(parts)
        writer.finish()
        child = self.ctx("03")
        self.assertEqual(child.read("fixture.parquet", "01", filters=[("k","=",1)])["k"].tolist(),[1])
        self.assertEqual(pd.concat(list(child.parquet_batches("fixture.parquet","01")))["k"].tolist(), [0,1])
        (parts / "1.parquet").unlink()
        with self.assertRaises(FileNotFoundError):
            child.read("fixture.parquet","01")


class CacheTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        cfg = json.loads((ROOT / "configs/experiment.json").read_text())
        cfg.update(embedding_shard_size=2,embedding_batch_size=2,inference_shard_size=2,allow_model_download=False,device="cpu")
        self.ctx = SimpleNamespace(cfg=cfg,cache=self.root,force_cache_once=lambda *a,**k: False,
                                   input=lambda path:path,_runtime_models={})
        self.revision = patch.object(support,"_resolve_model",return_value="a"*40)
        self.revision.start()
        self.addCleanup(self.revision.stop)

    def test_vector_shard_repair(self):
        calls = []
        class FakeEncoder:
            def __init__(self,*args,**kwargs):
                assert kwargs["local_files_only"]
            def eval(self): return self
            def to(self,device): return self
            def encode(self,text,**kwargs):
                calls.append(tuple(text))
                return np.tile(np.array([1,0],dtype=np.float32),(len(text),1))
        frame = pd.DataFrame({"text_id":["c","a","b"],"text_model":["c","a","b"]})
        with mocked_module("sentence_transformers",SimpleNamespace(SentenceTransformer=FakeEncoder)):
            order, matrix, saved = support.embeddings(self.ctx,frame)
            self.assertEqual(order["text_id"].tolist(),["a","b","c"])
            self.assertEqual(matrix.shape,(3,2))
            support.embeddings(self.ctx,frame)
            self.assertEqual(calls,[("a","b"),("c",)])
            broken = next(self.root.rglob(saved["shards"][0]["file"]))
            broken.write_bytes(b"truncated")
            next(self.root.rglob("vectors.npy")).unlink()
            support.embeddings(self.ctx,frame)
            self.assertEqual(calls,[("a","b"),("c",),("a","b")])

    def test_classification_stream_and_repair(self):
        calls = []
        class FakeTokenizer:
            model_max_length = 2
            def __call__(self,text,paired,**options):
                if options.get("return_tensors"):
                    return {"input_ids":torch.ones((len(text),2),dtype=torch.long)}
                return {"input_ids":[list(range(len(value))) for value in text]}
        class FakeModel:
            def eval(self): return self
            def to(self,device): return self
            def __call__(self,*,input_ids):
                calls.append(len(input_ids))
                return SimpleNamespace(logits=torch.ones((len(input_ids),3)))
        def factory(value):
            return SimpleNamespace(from_pretrained=lambda *a,**k:value)
        fake = SimpleNamespace(AutoConfig=factory(SimpleNamespace(id2label={0:"neg",1:"neutral",2:"pos"})),
                               AutoTokenizer=factory(FakeTokenizer()),AutoModelForSequenceClassification=factory(FakeModel()))
        frame = pd.DataFrame({"input_id":["q","r","s"],"text":["long","x","y"]})
        with mocked_module("transformers",fake):
            stream,meta = support.classification_batches(self.ctx,"test","stub","main",frame,stream=True)
            results = pd.concat(stream)
            self.assertEqual(meta["completed"],3)
            self.assertTrue(results.iloc[0]["truncated"])
            self.assertEqual(meta["id2label"][0],"neg")
            self.assertTrue(support._valid_scores(results,frame["input_id"],3))
            next(self.root.rglob("000000000_000000002.parquet")).write_bytes(b"truncated")
            support.classification_batches(self.ctx,"test","stub","main",frame)
            self.assertEqual(calls,[2,1,2])
            empty,meta = support.classification_batches(self.ctx,"test","stub","main",frame.iloc[:0])
            self.assertTrue(empty.empty)
            self.assertEqual(meta["completed"],0)


class CoordinationTests(unittest.TestCase):
    def bucket_functions(self, windows, limit=25):
        cfg = {"study_timezone": "UTC", "phases": {}}
        event_columns = [*rules.EVENT_COLUMNS, "layers", "families", "layer_count", "family_count"]
        member_columns = [*rules.MEMBER_COLUMNS, "window_seconds"]
        evidence_columns = ["event_id", "source_event_id", *rules.EVIDENCE_COLUMNS[1:], "window_seconds"]
        schemas = {
            "coordination_candidate_inputs": rules.PAIR_COLUMNS,
            "coordination_candidate_pool": rules.PAIR_COLUMNS,
            "coordination_events": rules.EVENT_COLUMNS,
            "coordination_event_posts": member_columns,
            "coordination_event_evidence": [*rules.EVIDENCE_COLUMNS, "window_seconds"],
            "coordination_edges": rules.EDGE_COLUMNS,
            "coordination_family_edges": rules.EDGE_COLUMNS,
            "coordination_focus_edges": rules.EDGE_COLUMNS,
            "coordination_combined_events": event_columns,
            "coordination_combined_event_posts": member_columns,
            "coordination_combined_evidence": evidence_columns,
            "coordination_combined_edges": rules.EDGE_COLUMNS,
            "similarity": ["layer", "similarity", "window_seconds", "pair_count", "event_count"],
        }
        functions = extracted("04", {"stable_types", "save_frame", "process_bucket", "publish_fragments",
                                     "candidate_bucket", "summarize_family_edges"}, {
            "pd": pd, "np": np, "pa": pa, "pq": pq, "cfg": cfg, "schemas": schemas,
            "anchor_events": rules.anchor_events, "combine_events": rules.combine_events,
            "repeat_edge_summary": rules.repeat_edge_summary, "family_edge_summary": rules.family_edge_summary,
            "atomic_write": support.atomic_write, "fingerprint": support.fingerprint,
            "PARTITION_ROWS": 5, "WINDOWS": windows, "PAIR_BUCKETS": 8,
            "LEXICAL_THRESHOLD": 0.85, "MIN_REPEAT_EVENTS": 3,
            "INT_FIELDS": {"window_seconds", "pair_count", "event_count", "distinct_objects",
                           "active_days", "layer_count", "family_count"},
            "FLOAT_FIELDS": {"time_gap_seconds", "score", "similarity", "median_time_gap"},
            "BOOL_FIELDS": {"passes_repeat_rule"},
            "bounded": lambda count, name: self.assertLessEqual(count, limit),
            "thresholds_by_layer": {"near_duplicate": 0.85, "semantic": 0.9},
            "similarity_grids": {"near_duplicate": [0.8, 0.85]},
            "strict_by_post": pd.Series(dtype="string"),
            "ctx": SimpleNamespace(record=lambda path: path),
        })
        return schemas, functions

    def test_bucket_publication_matches_single_partition(self):
        schemas, functions = self.bucket_functions([10, 60])
        posts = pd.DataFrame({
            "post_uri": [f"p{i:02d}" for i in range(10)],
            "author_did": ["a"] * 5 + ["b"] * 5,
            "created_at_utc": pd.Timestamp("2024-12-01", tz="UTC") + pd.to_timedelta(list(range(5)) + list(range(2, 7)), unit="s"),
            "shared_url": ["example.com/x"] * 10,
        })
        blocks = list(rules.iter_rolling_pairs(posts, "shared_url", 60, chunk_size=4))
        with tempfile.TemporaryDirectory() as dirname:
            folder = Path(dirname)
            parts = [functions["save_frame"](folder / f"part{i}.parquet", frame)
                     for i, frame in enumerate(blocks)]
            one = functions["save_frame"](folder / "complete.parquet", pd.concat(blocks))
            multi = functions["process_bucket"](parts, folder, "multi")["parts"]
            single = functions["process_bucket"]([one], folder, "single")["parts"]
            published = {}
            for key in ("coordination_combined_events", "coordination_combined_event_posts",
                        "coordination_combined_evidence", "coordination_combined_edges",
                        "coordination_focus_edges"):
                frames = []
                for name, part_map in (("multi", multi), ("single", single)):
                    path = functions["publish_fragments"](
                        [folder / part["path"] for part in part_map if part["table"] == key],
                        folder / f"{name}_{key}.parquet", schemas[key])
                    published[f"{key}.parquet"] = path
                    frames.append(pd.read_parquet(path))
                pd.testing.assert_frame_equal(*frames)
                if key == "coordination_combined_events":
                    self.assertEqual(frames[0]["pair_count"].tolist(), [25, 25])
                elif key == "coordination_combined_event_posts":
                    self.assertEqual(frames[0].loc[frames[0]["window_seconds"].eq(60), "post_uri"].nunique(), 10)
                elif key == "coordination_combined_evidence":
                    self.assertEqual(len(frames[0]), 50)
                elif key == "coordination_combined_edges":
                    self.assertFalse(frames[0]["passes_repeat_rule"].any())
                else:
                    self.assertTrue(frames[0].empty)
            fixture = SimpleNamespace(
                processed=folder, checked_output=lambda path, *args, **kwargs: published[path.name],
                cfg={"main_window_seconds": 10},
            )
            self.assertEqual(support.coordination_post_uris(fixture),
                             {"candidate": set(posts["post_uri"]), "repeat": set()})

    def test_04_bucket_and_06_graph_keep_family_and_shared_evidence_separate(self):
        schemas, functions = self.bucket_functions([10], limit=25)
        origin = pd.Timestamp("2026-10-10T16:00:00Z")

        def layer_pairs(layer, key, members):
            frame = pd.DataFrame(members, columns=["post_uri", "author_did", "seconds"])
            frame["created_at_utc"] = origin + pd.to_timedelta(frame["seconds"], unit="s")
            frame[layer] = key
            return pd.concat(rules.iter_rolling_pairs(frame, layer, 10, chunk_size=2)).assign(
                layer=layer, family=rules.family_for(layer), sublayer=layer)

        blocks = []
        for layer in ("shared_url", "exact_text", "shared_hashtag"):
            for i, seconds in enumerate((1, 100, 200)):
                object_key = "object-b" if layer == "shared_hashtag" and i == 2 else "object-a"
                blocks.append(layer_pairs(layer, object_key, [
                    (f"{layer}-a{i}", "a", seconds-1), (f"{layer}-b{i}", "b", seconds)]))

        # 第二个账号对的同文事件同时桥接同链与同标签事件。
        bridge = {
            f"{actor}{i}": (f"{actor}{i}", actor, t)
            for actor, times in (("e", (-1,0,3,5)), ("f", (0,1,4,5)))
            for i, t in enumerate(times)
        }
        for layer, keys in (
            ("shared_url", ("e0","f0","e2","f2")),
            ("shared_hashtag", ("e1","f1","e3","f3")),
            ("exact_text", ("e2","f2","e3","f3")),
        ):
            members = [(uri, actor, t+400) for uri, actor, t in (bridge[key] for key in keys)]
            blocks.append(layer_pairs(layer, layer, members))

        def publish(folder, inputs):
            folder.mkdir()
            index = {}
            for i, chunks in enumerate(inputs):
                parts = [functions["save_frame"](folder / f"in_{i}_{j}.parquet", chunk)
                         for j, chunk in enumerate(chunks)]
                result = functions["process_bucket"](parts, folder, f"out_{i}")["parts"]
                for part in result:
                    index.setdefault(part["table"], []).append(folder / part["path"])
            names = ("coordination_edges", "coordination_family_edges", "coordination_combined_edges",
                     "coordination_combined_events", "coordination_combined_event_posts",
                     "coordination_combined_evidence", "coordination_events")
            result = {}
            for name in names:
                path = functions["publish_fragments"](index[name], folder / f"{name}.parquet", schemas[name])
                frame = pd.read_parquet(path)
                result[name] = frame.sort_values(frame.columns.tolist()).reset_index(drop=True)
            return result

        whole = pd.concat(blocks, ignore_index=True)
        buckets = functions["candidate_bucket"](whole)
        by_bucket = [block.sample(frac=1, random_state=22) for _, block in whole.groupby(buckets)]
        self.assertEqual(len(by_bucket), 2)
        with tempfile.TemporaryDirectory() as dirname:
            folder = Path(dirname)
            single = publish(folder / "single", [[whole]])
            partitioned = publish(folder / "partitioned", [
                [block.iloc[:2], block.iloc[2:]] for block in reversed(by_bucket)
            ])
            for label, df in single.items():
                pd.testing.assert_frame_equal(df, partitioned[label])
            family_path = folder / "partitioned" / "coordination_family_edges.parquet"
            with duckdb.connect() as db:
                db.read_parquet(str(family_path)).create_view("coordination_family_edges")
                counts = functions["summarize_family_edges"](db).set_index("family")
            self.assertEqual(int(counts.loc["same_hashtag", "qualifying_events"]), 3)
            self.assertEqual(int(counts.loc["same_link", "qualifying_pairs"]), 0)
            self.assertEqual(int(counts.loc["same_text", "qualifying_pairs"]), 0)

        edges = single["coordination_family_edges"]
        pair = edges.loc[edges["source_did"].eq("a")].set_index("family")
        for family in ("same_text", "same_link"):
            self.assertEqual(pair.loc[family, ["event_count", "distinct_objects", "active_days"]].tolist(), [3, 1, 1])
            self.assertFalse(pair.loc[family, "passes_repeat_rule"])
        graphs = extracted("06", {"make_coordination_graph"}, {"pd":pd, "nx":nx})
        for family, frame in edges.groupby("family"):
            graph = graphs["make_coordination_graph"](frame, include_all_nodes=False)
            if family == "same_hashtag":
                self.assertEqual(graph["a"]["b"]["weight"], 3)
            else:
                self.assertEqual(graph.number_of_edges(), 0)

        score_pairs = extracted("05", {"score_pairs"}, {
            "np": np, "fixed_anchor_totals": rules.fixed_anchor_totals, "window_ns": 10**10, "repeat": 3,
        })["score_pairs"]
        uri_authors = pd.concat([
            whole[["post_a","source_did"]].set_axis(["uri","actor"],axis=1),
            whole[["post_b","target_did"]].set_axis(["uri","actor"],axis=1),
        ]).drop_duplicates().sort_values("uri")
        self.assertTrue(uri_authors["uri"].is_unique)
        uri_index = pd.Index(uri_authors["uri"])
        original_authors = pd.factorize(uri_authors["actor"])[0]
        for layer, frame in whole.groupby("layer"):
            a, b = (uri_index.get_indexer(frame[column]) for column in ("post_a","post_b"))
            objects = pd.factorize(frame["object_key"])[0]
            later = pd.to_datetime(frame["event_end_utc"],utc=True).astype("datetime64[ns, UTC]").astype(np.int64).to_numpy()
            values = score_pairs(a,b,objects,later,np.zeros(len(frame),dtype=np.int64),original_authors)
            reference = single["coordination_edges"]
            focus = reference.loc[reference["layer"].eq(layer) & reference["passes_repeat_rule"]]
            self.assertEqual(values, (len(focus),int(focus["event_count"].sum())))
            self.assertEqual(values, (1,3) if layer=="shared_hashtag" else (0,0))

        combined = single["coordination_combined_events"]
        self.assertTrue(combined["event_id"].is_unique)
        connected = combined.loc[combined["source_did"].eq("e")]
        self.assertEqual(connected[["pair_count", "layer_count", "family_count"]].values.tolist(), [[10,3,3]])
        self.assertEqual(connected.iloc[0]["event_anchor_utc"], origin + pd.Timedelta(seconds=400))
        self.assertEqual(connected.iloc[0]["event_last_evidence_utc"], origin + pd.Timedelta(seconds=405))
        event_id = connected.iloc[0]["event_id"]
        evidence = single["coordination_combined_evidence"]
        self.assertEqual(set(evidence.loc[evidence["post_a"].eq("e3") & evidence["post_b"].eq("f3"), "event_id"]), {event_id})
        self.assertEqual(evidence.loc[evidence["event_id"].eq(event_id), "source_event_id"].nunique(), 3)
        self.assertTrue(evidence["source_event_id"].isin(single["coordination_events"]["event_id"]).all())
        members = single["coordination_combined_event_posts"]
        self.assertTrue(members["event_id"].isin(combined["event_id"]).all())
        self.assertEqual(set(members.loc[members["event_id"].eq(event_id),"post_uri"]), set(bridge))

    def test_04_counts_one_body_across_exact_views_without_changing_05_sublayers(self):
        schemas, functions = self.bucket_functions([60])
        origin = pd.Timestamp("2026-10-10T14:00:00Z")
        body = "a long identical political statement"
        blocks = []
        for actors, hosts in (
            (("a","b"), ("example.com",)*3),
            (("e","f"), ("example.com","example.net","example.org")),
        ):
            posts = []
            for number, host in enumerate(hosts):
                for offset, actor in enumerate(actors):
                    posts.append({
                        "post_uri": f"{actor}{number}", "author_did": actor,
                        "created_at_utc": origin + pd.Timedelta(seconds=200*number+offset),
                        "exact_text": f"{body} https://{host}", "exact_text_no_url": body,
                    })
            frame = pd.DataFrame(posts)
            for layer, sublayer in (("exact_text","full_text"),("exact_text_no_url","url_removed")):
                blocks.extend(part.assign(layer=layer, family="same_text", sublayer=sublayer)
                              for part in rules.iter_rolling_pairs(frame,layer,60,chunk_size=2))
        pairs = pd.concat(blocks,ignore_index=True)
        shuffle = pairs.sample(frac=1,random_state=37)
        names = ("coordination_edges","coordination_family_edges","coordination_combined_edges",
                 "coordination_events","coordination_combined_events","coordination_combined_evidence",
                 "coordination_combined_event_posts")

        def publish(folder, partitions):
            folder.mkdir()
            index = []
            for number,chunks in enumerate(partitions):
                parts = [functions["save_frame"](folder / f"in_{number}_{i}.parquet",chunk)
                         for i,chunk in enumerate(chunks)]
                index.extend(functions["process_bucket"](parts,folder,f"results_{number}")["parts"])
            product = {}
            for name in names:
                sources = [folder / entry["path"] for entry in index if entry["table"] == name]
                path = functions["publish_fragments"](sources,folder / f"{name}.parquet",schemas[name])
                frame = pd.read_parquet(path)
                product[name] = frame.sort_values(frame.columns.tolist()).reset_index(drop=True)
            return product

        with tempfile.TemporaryDirectory() as dirname:
            folder = Path(dirname)
            single = publish(folder / "single",[[pairs]])
            buckets = functions["candidate_bucket"](shuffle)
            partitions = [[frame.iloc[:2],frame.iloc[2:]] for _,frame in shuffle.groupby(buckets)]
            self.assertEqual(len(partitions),2)
            multipart = publish(folder / "multipart",partitions)
            for name in names:
                pd.testing.assert_frame_equal(single[name],multipart[name])
            fixture = SimpleNamespace(
                processed=folder / "multipart",checked_output=lambda path, *args, **kwargs: path,
                cfg={"main_window_seconds":60},
            )
            self.assertEqual(support.coordination_post_uris(fixture),{
                "candidate":{*pairs["post_a"],*pairs["post_b"]},"repeat":set(),
            })

        make_graph = extracted("06",{"make_coordination_graph"},{"pd":pd,"nx":nx})["make_coordination_graph"]
        for name in ("coordination_family_edges","coordination_combined_edges"):
            self.assertEqual(make_graph(single[name],include_all_nodes=False).number_of_edges(),0)
            actual = single[name].set_index("source_did")
            for actor in ("a","e"):
                row = actual.loc[actor]
                self.assertEqual(row[["event_count","distinct_objects","active_days"]].tolist(),[3,1,1])
                self.assertFalse(row["passes_repeat_rule"])

        sublayers = single["coordination_edges"].set_index(["layer","source_did"])
        self.assertEqual(sublayers["distinct_objects"].to_dict(),{
            ("exact_text","a"):1,("exact_text","e"):3,("exact_text_no_url","a"):1,("exact_text_no_url","e"):1,
        })
        score_pairs = extracted("05",{"score_pairs"},{
            "np":np,"fixed_anchor_totals":rules.fixed_anchor_totals,"window_ns":60*10**9,"repeat":3,
        })["score_pairs"]
        all_uris = pd.Index(sorted({*pairs["post_a"],*pairs["post_b"]}))
        authors = pd.factorize(all_uris.str[0])[0]
        for layer, rows in pairs.groupby("layer"):
            a,b = (all_uris.get_indexer(rows[k]) for k in ("post_a","post_b"))
            objects = pd.factorize(rows["object_key"])[0]
            later = rows["event_end_utc"].astype("datetime64[ns, UTC]").astype("int64").to_numpy()
            observed = score_pairs(a,b,objects,later,np.zeros(len(rows),dtype="int64"),authors)
            qualified = sublayers.loc[layer].query("passes_repeat_rule")
            self.assertEqual(observed,(len(qualified),int(qualified["event_count"].sum())))
            self.assertEqual(observed,(1,3) if layer=="exact_text" else (0,0))
        evidence = single["coordination_combined_evidence"]
        self.assertEqual(len(evidence),12)
        self.assertEqual(evidence["source_event_id"].nunique(),12)
        self.assertTrue(evidence["source_event_id"].isin(single["coordination_events"]["event_id"]).all())
        self.assertEqual(set(evidence["object_key"]),set(pairs["object_key"]))

    def test_score_tiles_own_boundary_once_and_retain_same_author(self):
        calls = extracted("04", {"scored_tiles", "scored_candidates"}, {
            "pd": pd, "np": np, "MAX_WINDOW": 60, "PARTITION_ROWS": 2,
            "cfg": {"coordination_block_size": 2}, "PAIR_COLUMNS": rules.PAIR_COLUMNS,
            "canonical_pair": rules.canonical_pair, "canonical_post_pair": rules.canonical_post_pair,
            "family_for": rules.family_for,
        })
        frame = pd.DataFrame({
            "post_uri": ["p1", "p2", "p3", "p4"],
            "author_did": ["one", "one", "two", "three"],
            "created_at_utc": pd.Timestamp("2024-12-01", tz="UTC") + pd.to_timedelta([59, 60, 119, 120], unit="s"),
            "local_date": ["2024-12-01"] * 4,
        })
        pairs = pd.concat([block for tile in calls["scored_tiles"](frame)
                           for block in calls["scored_candidates"](
                               tile, "semantic", "embedding_cosine", 0.9,
                               lambda _: lambda i, j: np.ones((len(i), len(j))), lambda a, b: "x")])
        self.assertEqual(list(zip(pairs["post_a"], pairs["post_b"])),
                         [("p1", "p2"), ("p1", "p3"), ("p2", "p3"), ("p2", "p4"), ("p3", "p4")])
        self.assertEqual(pairs["time_gap_seconds"].max(), 60)
        self.assertEqual(int(pairs["source_did"].eq(pairs["target_did"]).sum()), 1)

    def test_holdout_keeps_discovery_pairs_and_excludes_boundary_evidence(self):
        events = pd.DataFrame({
            "event_id": ["d1","d2","boundary","v1","v2"],
            "family": "combined", "layer": "combined", "sublayer": "shared_post_evidence",
            "window_seconds": 60, "time_gap_seconds": 20,
            "source_did": ["a","a","a","a","c"], "target_did": ["b","b","b","b","d"],
            "object_key": "combined_digest",
            "local_date": ["2026-11-02"] * 3 + ["2026-11-03"] * 2,
            "event_start_utc": pd.to_datetime(["2026-11-02T12:00Z","2026-11-02T18:00Z",
                                                "2026-11-02T23:59Z","2026-11-03T13:00Z","2026-11-03T13:20Z"]),
            "event_last_evidence_utc": pd.to_datetime(["2026-11-02T12:01Z","2026-11-02T18:01Z",
                                                        "2026-11-03T00:01Z","2026-11-03T13:01Z","2026-11-03T13:21Z"]),
        })
        evidence = pd.DataFrame({"event_id":events["event_id"],"family":"same_link",
                                 "object_key":["first","second","third","first","first"]})
        env = extracted("05", {"summarize_holdout"}, {"pd":pd,"repeat_edge_summary":rules.repeat_edge_summary})
        result = env["summarize_holdout"](events, evidence, ("2026-10-01","2026-11-02"),
                                           ("2026-11-03","2026-11-15"), "UTC", 2)
        self.assertEqual(list(zip(result["source_did"],result["target_did"])), [("a","b")])
        self.assertEqual(result.loc[0,"discovery_events"], 2)
        self.assertEqual(result.loc[0,"validation_events"], 1)
        self.assertFalse(result.loc[0,"validation_passes_repeat_rule"])

    def test_five_by_five_and_chunk_boundary(self):
        import coordination_rules as rules
        runs = pd.DataFrame({
            "post_uri":[f"{did}:{i}" for did in ("A","B") for i in range(5)],
            "author_did":["A"]*5+["B"]*5,
            "created_at_utc":pd.to_datetime(["2026-10-02T03:59:59Z"]*5+["2026-10-02T04:00:09Z"]*5,utc=True),
            "object_key":["shared"]*10,
        })
        def pairs(size):
            pieces = list(rules.iter_rolling_pairs(runs,"object_key",10,chunk_size=size))
            return pd.concat(pieces,ignore_index=True).assign(layer="shared_url",family="same_link",sublayer="url")
        one,many = pairs(50),pairs(3)
        pd.testing.assert_frame_equal(one,many)
        events,members,evidence = rules.anchor_events(many)
        self.assertEqual(len(events),1)
        self.assertEqual(events.iloc[0]["pair_count"],25)
        self.assertEqual(events.iloc[0]["local_date"],"2026-10-02")
        self.assertEqual(members["post_uri"].nunique(),10)
        self.assertEqual(len(evidence),25)
        self.assertEqual(len(list(rules.iter_rolling_pairs(runs.loc[runs["author_did"].eq("A")],"object_key",10))),0)
        self.assertFalse(rules.eligible_text_coordination("🎉 https://example.com/a/long/path"))
        self.assertTrue(rules.eligible_text_coordination("one two three four"))

    def test_multilayer_same_pair_and_unrelated_object(self):
        import coordination_rules as rules
        runs = pd.DataFrame({
            "post_uri":["p1","p2","p3","p4"],"author_did":["A","B","A","B"],
            "created_at_utc":pd.to_datetime(["2026-10-02T04:00:00Z","2026-10-02T04:00:01Z",
                                            "2026-10-02T04:00:02Z","2026-10-02T04:00:03Z"],utc=True),
            "object_key":["one","one","two","two"],
        })
        raw = pd.concat(list(rules.iter_rolling_pairs(runs,"object_key",10)),ignore_index=True)
        first = raw.assign(layer="shared_url",family="same_link",sublayer="url")
        second = raw.iloc[:1].assign(layer="shared_quote",family="same_quote",sublayer="quote")
        third = raw.iloc[:1].assign(layer="exact_text",family="same_text",sublayer="full_text")
        events,_,evidence = rules.anchor_events(pd.concat([first,second,third],ignore_index=True))
        combined,_,evidence = rules.combine_events(events,evidence)
        self.assertEqual(len(combined),2)
        self.assertEqual(sorted(combined["family_count"].tolist()),[1,3])
        self.assertEqual(len(evidence),4)

    def test_repeat_thresholds_and_anchor_boundary(self):
        import coordination_rules as rules
        ticks = np.array([0,10,11,23])*10**9
        src = np.repeat(1,4); dst = np.repeat(2,4)
        obj = np.repeat(10,4)
        across_days = np.array([1,1,1,2])
        self.assertEqual(rules.fixed_anchor_totals(src,dst,obj,ticks,across_days,10**10,3),(1,3))
        self.assertEqual(rules.fixed_anchor_totals(src,dst,obj,ticks,across_days,10**10,5),(0,0))
        self.assertEqual(rules.fixed_anchor_totals(src,dst,obj,ticks,np.repeat(1,4),10**10,2),(0,0))


class SelectedNotebookTests(unittest.TestCase):
    def test_exchangeability_in_m3_and_m4(self):
        times = pd.to_datetime(["2026-11-01T05:01:00Z", "2026-11-01T05:04:00Z",
                                "2026-11-01T06:01:00Z", "2026-11-01T06:05:00Z"], utc=True).as_unit("ns").asi8
        objects = np.array([1, 1, 1, 1])
        positions = np.arange(4)
        authors = np.array([1, 2, 2, 3])
        env = extracted("05", {"m3_authors", "m4_shuffler"}, {
            "np": np, "pd": pd, "nanos": 10**9, "seed": 42, "participants": authors,
            "hour_rows": [positions[:2], positions[2:]], "cfg": {"study_timezone": "America/New_York"},
            "derive_pairs": lambda obj, pos, clock, day: (obj, pos, clock, day),
        })
        result = env["m3_authors"](4)
        np.testing.assert_array_equal(np.sort(result[:2]), [1, 2])
        np.testing.assert_array_equal(np.sort(result[2:]), [2, 3])
        obj, pos, shifted, _ = env["m4_shuffler"](objects, positions, times)(4)
        np.testing.assert_array_equal(obj, objects)
        np.testing.assert_array_equal(pos, positions)
        np.testing.assert_array_equal(np.sort(shifted[:2]), times[:2])
        np.testing.assert_array_equal(np.sort(shifted[2:]), times[2:])

    def test_topic_protected_word_and_sentiment_label_order(self):
        env = extracted("07", {"normalize_word", "topic_document", "topic_tokenizer"},
                        {"re": re, "unicodedata": unicodedata, "stop_final": {"the"}})
        tokenizer = env["topic_tokenizer"]
        self.assertIn("not", tokenizer(env["topic_document"]("the didn't", "en"), {"the"}))
        self.assertNotIn("the", tokenizer(env["topic_document"]("the vote", "en"), {"the"}))
        self.assertIn("the", tokenizer(env["topic_document"]("the", "unknown"), {"the"}))
        labels = extracted("08", {"normalize_label", "sentiment_label_map"}, {})["sentiment_label_map"]
        mapping, valid = labels({"id2label": {"0": "positive", "1": "neutral", "2": "negative"}})
        self.assertTrue(valid)
        self.assertEqual(mapping[0], "positive")

    def test_stance_incomplete_and_conflicting_hypotheses(self):
        env = extracted("09", {"score_vector", "nli_labels", "_summarize_stance_chunk"}, {
            "np": np, "pd": pd, "json": json, "STANCE_MIN_SCORE": .7, "STANCE_MIN_MARGIN": .15,
            "STANCE_MODEL": "mock", "STANCE_REVISION": "mock",
        })
        kinds = ["support", "oppose", "unclear"]
        inputs = pd.DataFrame({"input_id": kinds, "kind": kinds, "text_hash": "one", "target": "example"})
        scores = pd.DataFrame({
            "input_id": kinds, "logits": [[1., 2., 3.]] * 3, "truncated": False, "status": "predicted",
            "probabilities": [[.05, .9, .05], [.1, .2, .7], [.1, .2, .7]],
        })
        meta = {"id2label": {0: "contradiction", 1: "entailment", 2: "neutral"}, "model_revision": "mock"}
        reduce = env["_summarize_stance_chunk"]
        self.assertEqual(reduce(inputs, [scores], meta).iloc[0]["stance_label"], "support")
        missing = reduce(inputs.iloc[:2], [scores.iloc[:2]], meta).iloc[0]
        self.assertTrue(pd.isna(missing["stance_label"]))
        self.assertEqual(missing["status"], "model_failed")
        scores.at[1, "probabilities"] = [.03, .94, .03]
        self.assertEqual(reduce(inputs, [scores], meta).iloc[0]["stance_label"], "conflict_uncertain")

    def test_stance_benchmark_reports_metrics_and_thresholds(self):
        import hashlib
        def fake_batches(ctx, key, model, revision, queries, **options):
            values = queries["hypothesis"].map(lambda item: .93 if item.startswith("support ") else .1)
            scores = pd.DataFrame({
                "input_id": queries["input_id"],
                "status": "predicted", "truncated": False, "logits": [[0., 1., 0.]] * len(queries),
                "probabilities": [[(1-v)/2,v,(1-v)/2] for v in values],
            })
            return iter([scores]), {"id2label": {0:"contradiction",1:"entailment",2:"neutral"}, "model_revision":"mock"}
        with tempfile.TemporaryDirectory() as dirname:
            root = Path(dirname)
            fixture = root / "sample.csv"
            pd.DataFrame({"text":["I endorse it"],"target":["example"],"label":["FAVOR"]}).to_csv(fixture,index=False)
            env = extracted("09", {"score_vector", "nli_labels", "_summarize_stance_chunk", "evaluate_public_benchmark"}, {
                "hashlib": hashlib,"np": np,"pd": pd,"json": json,"Path": Path,
                "STANCE_BATCH": 1,"STANCE_MIN_SCORE": .7,"STANCE_MIN_MARGIN": .15,
                "STANCE_MODEL": "mock","STANCE_REVISION": "mock","ModelUnavailable": support.ModelUnavailable,
                "ctx": SimpleNamespace(root=root,input=lambda path:path),
                "cfg": {"stance_benchmark_label_map":{"FAVOR":"support"}},
                "hypotheses": lambda target:{kind:f"{kind} {target}" for kind in ("support","oppose","unclear")},
                "classification_batches": fake_batches,
            })
            result = env["evaluate_public_benchmark"](fixture,run=True)
            self.assertEqual(result["status"],"computed")
            self.assertEqual(result["accuracy"],1)
            self.assertEqual(result["per_class"]["support"]["support"],1)
            self.assertEqual(len(result["threshold_metrics"]),9)

    def test_preprocessing_nullable_types(self):
        env = extracted("01",{"parse_bool","normalize_bool_series","normalize_nonnegative_int"},{"np":np,"pd":pd})
        values = env["normalize_bool_series"](pd.Series(["1","0","true",False,"",None,"unknown"]))
        self.assertEqual(str(values.dtype),"boolean")
        self.assertEqual(values.iloc[:4].tolist(),[True,False,True,False])
        self.assertTrue(values.iloc[4:].isna().all())
        counts = env["normalize_nonnegative_int"](pd.Series(["0","1","-1","1.5","invalid",None]))
        self.assertEqual(str(counts.dtype),"Int64")
        self.assertEqual(counts.iloc[:2].tolist(),[0,1])
        self.assertTrue(counts.iloc[2:].isna().all())

    def test_account_registration_prefers_first_available_snapshot(self):
        env = extracted("03", {"parse_timestamp_series","account_registration_snapshot","interval_features"}, {
            "pd": pd,"np": np,"cfg":{"memory_min_intervals":20},
        })
        posts = pd.DataFrame({
            "author_did": ["did:b","did:a","did:a","did:a"],
            "post_uri": ["b1","a3","a1","a2"],
            "created_at_utc": pd.to_datetime(["2026-11-01T05:00Z","2026-11-01T07:00Z",
                                              "2026-11-01T05:00Z","2026-11-01T06:00Z"]),
            "author_created_at_norm": [None,"2020-03-04T12:00:00Z",None,"2024-01-01T04:30:00.100Z"],
            "timestamp_delta_seconds": [-2,4,-1,1],
        })
        registered = env["account_registration_snapshot"](posts)
        self.assertEqual(registered.loc["did:a","post_uri"],"a2")
        self.assertEqual(registered.loc["did:a","author_created_at"],pd.Timestamp("2024-01-01T04:30:00.100Z"))
        self.assertNotIn("did:b",registered.index)
        single = env["interval_features"](posts.iloc[:1])
        self.assertTrue(pd.isna(single["min_interval_seconds"]))
        self.assertEqual(single["time_bias_median_seconds"],-2)
        self.assertEqual(single["negative_time_bias_share"],1)

    def test_directed_disconnected_paths(self):
        env = extracted("06", {"centrality_table"}, {
            "np": np, "pd": pd, "ig": ig, "PAGERANK_ALPHA": .85, "SEED": 42,
            "cfg": {"network_centrality_cap":2,"betweenness_sample":4},
        })
        graph = ig.Graph(n=4,edges=[(0,1),(1,2)],directed=True)
        graph.vs["name"] = ["a","bridge","b","isolated"]
        graph.es["weight"] = [2,3]
        result = env["centrality_table"](graph,"directed").set_index("did")
        self.assertEqual(result.loc["bridge","betweenness"],1)
        self.assertEqual(result.loc["isolated","closeness_out"],0)
        self.assertGreater(result.loc["a","closeness_out"],result.loc["a","closeness_in"])
        self.assertEqual(result.loc["bridge","in_strength"],2)
        self.assertEqual(result.loc["bridge","out_strength"],3)
        empty = graph.induced_subgraph([])
        self.assertTrue(env["centrality_table"](empty,"empty").empty)

    def test_zero_mad_and_zero_post_denominator(self):
        env = extracted("10",{"label_peaks","rates"},{"np":np,"pd":pd})
        frame = pd.DataFrame({"posts":[30]*7+[0],"repeat_events":[0]*6+[4,0],
                              "repeat_events_per_1000":[0.]*6+[1000*4/30,np.nan]})
        _,flag,_,rule = env["label_peaks"](frame,4,"repeat",{
            "peak_min_posts":20,"peak_min_events":3,"peak_threshold":3.5,"peak_zero_mad_min_increase":10})
        self.assertTrue(flag.iloc[6])
        self.assertEqual(rule[6],"zero_mad_increment")
        self.assertFalse(flag.iloc[7])
        self.assertEqual(rule[7],"zero_denominator")

    def test_missing_optional_summary(self):
        available = extracted("11",{"available"},{"runs":{},"ctx":None})["available"]
        self.assertIsNone(available("post_topics.parquet","07"))


class ReportingRegressionTests(unittest.TestCase):
    """只验证 02/03/11 的局部报告口径函数，不执行 Notebook 单元。"""

    def test_label_resolution_counts_only_confirmed_active_state(self):
        helpers = extracted("03", {"parse_label_items", "resolve_label_records"}, {"json": json, "pd": pd, "re": re})
        parse, resolve = helpers["parse_label_items"], helpers["resolve_label_records"]
        revoked = resolve(parse('[{"val":"spam","src":"moderator","neg":true}]'))
        active = resolve(parse('[{"val":"spam","src":"moderator","neg":false}]'))
        conflict = resolve(parse('[{"val":"spam","src":"moderator","neg":false},{"val":"spam","src":"moderator","neg":true}]'))
        self.assertEqual(revoked[0]["status"], "negated")
        self.assertEqual(active[0]["status"], "active")
        self.assertEqual(conflict[0]["status"], "unresolved")
        ordered = resolve(parse(
            '[{"val":"spam","src":"moderator","neg":true,"cts":"2024-01-01T00:00:00Z"},'
            '{"val":"spam","src":"moderator","neg":false,"cts":"2024-01-02T00:00:00Z"}]'
        ))
        self.assertEqual(ordered[0]["status"], "active")
        naive = resolve(parse(
            '[{"val":"spam","src":"moderator","neg":true,"cts":"2024-01-01T00:00:00"},'
            '{"val":"spam","src":"moderator","neg":false,"cts":"2024-01-02T00:00:00"}]'
        ))
        self.assertEqual(naive[0]["status"], "unresolved")
        partial = resolve(parse(
            '[{"val":"spam","src":"moderator","neg":true,"cts":"2024-01-01T00:00:00Z"},'
            '{"val":"spam","src":"moderator","neg":false}]'
        ))
        self.assertEqual(partial[0]["status"], "unresolved")

    def test_report_case_counts_detection_layer_and_family_separately(self):
        count_types = extracted("11", {"count_detection_types"}, {"pd": pd})["count_detection_types"]
        evidence = pd.DataFrame({
            "layer": ["exact_text", "near_duplicate", "shared_url"],
            "family": ["same_text", "same_text", "same_link"],
        })
        self.assertEqual(count_types(evidence.iloc[:2]), {"layer_types": 2, "family_types": 1})
        self.assertEqual(count_types(evidence), {"layer_types": 3, "family_types": 2})
        self.assertEqual(count_types(evidence.iloc[:0]), {"layer_types": 0, "family_types": 0})


class CoordinationRuleRegressionTests(unittest.TestCase):
    """只验证公共协同规则；不运行 Notebook 单元或读取正式数据。"""

    @staticmethod
    def _event(event_id, seconds, *, family="same_link", layer="shared_url", object_key="obj"):
        anchor = pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(seconds=seconds)
        return {
            "layer": layer, "family": family, "sublayer": layer, "window_seconds": 10,
            "event_id": event_id, "source_did": "a", "target_did": "b", "object_key": object_key,
            "event_start_utc": anchor, "event_anchor_utc": anchor, "event_end_utc": anchor,
            "event_last_evidence_utc": anchor, "time_gap_seconds": 1.0, "pair_count": 1,
            "score": 1.0, "local_date": "2025-12-31", "phase": "outside",
        }

    @staticmethod
    def _evidence(event_id, layer, object_key, post_a, post_b):
        return {
            "event_id": event_id, "layer": layer, "family": rules.family_for(layer),
            "sublayer": layer, "object_key": object_key, "post_a": post_a,
            "post_b": post_b, "score": 1.0,
        }

    @staticmethod
    def _sorted(frame, columns):
        return frame.sort_values(columns, kind="mergesort").reset_index(drop=True)

    def test_family_summary_keeps_same_anchor_ids_and_evidence_separate(self):
        events = []
        evidence = []
        for family, layer in (("same_link", "shared_url"), ("same_text", "exact_text")):
            for number, seconds in enumerate((0, 100, 200), 1):
                event_id = f"{family}-{number}"
                events.append(self._event(event_id, seconds, family=family, layer=layer,
                                          object_key="same-object"))
                evidence.append(self._evidence(event_id, layer, "same-object",
                                                f"{family}-a{number}", f"{family}-b{number}"))
        events = pd.DataFrame(events)
        evidence = pd.DataFrame(evidence)
        result = rules.family_edge_summary(events, evidence, timezone="UTC", min_repeat_events=3)
        result = self._sorted(result, ["family", "source_did", "target_did"])
        self.assertEqual(result["family"].tolist(), ["same_link", "same_text"])
        self.assertEqual(result[["event_count", "distinct_objects", "active_days"]].values.tolist(),
                         [[3, 1, 1], [3, 1, 1]])
        self.assertFalse(result["passes_repeat_rule"].any())
        shuffled = rules.family_edge_summary(
            events.sample(frac=1, random_state=11), evidence.sample(frac=1, random_state=17),
            timezone="UTC", min_repeat_events=3,
        )
        pd.testing.assert_frame_equal(
            result,
            self._sorted(shuffled, ["family", "source_did", "target_did"]),
            check_dtype=False,
        )

    def test_multi_hit_merge_keeps_one_fixed_window_event_and_foreign_keys(self):
        events = pd.DataFrame([
            self._event("e0", 0, object_key="obj0"),
            self._event("e1", 1, object_key="obj1"),
            self._event("e4", 4, object_key="obj4"),
        ])
        evidence = pd.DataFrame([
            self._evidence("e0", "shared_url", "obj0", "a0", "b0"),
            self._evidence("e1", "shared_url", "obj1", "a1", "b1"),
            self._evidence("e4", "shared_url", "obj4", "a0", "b0"),
            self._evidence("e4", "shared_url", "obj4", "a1", "b1"),
        ])
        combined, members, combined_evidence = rules.combine_events(events, evidence, timezone="UTC")
        self.assertEqual(len(combined), 1)
        row = combined.iloc[0]
        self.assertEqual(row[["pair_count", "layer_count", "family_count"]].tolist(), [2, 1, 1])
        self.assertEqual(row["event_anchor_utc"], pd.Timestamp("2026-01-01T00:00:00Z"))
        self.assertEqual(set(combined_evidence["source_event_id"]), {"e0", "e1", "e4"})
        self.assertEqual(combined_evidence["event_id"].nunique(), 1)
        self.assertEqual(combined_evidence["combined_event_id"].nunique(), 1)
        self.assertTrue(set(members["event_id"]).issubset(set(combined["event_id"])))
        self.assertEqual(set(members["post_uri"]), {"a0", "a1", "b0", "b1"})
        shuffled, _, shuffled_evidence = rules.combine_events(
            events.sample(frac=1, random_state=9), evidence.sample(frac=1, random_state=13), timezone="UTC"
        )
        pd.testing.assert_frame_equal(
            self._sorted(combined, ["event_id"]), self._sorted(shuffled, ["event_id"]), check_dtype=False
        )
        pd.testing.assert_frame_equal(
            self._sorted(combined_evidence, ["source_event_id", "post_a", "post_b"]),
            self._sorted(shuffled_evidence, ["source_event_id", "post_a", "post_b"]),
            check_dtype=False,
        )

    def test_fixed_anchor_endpoint_and_unrelated_same_second(self):
        events = pd.DataFrame([
            self._event("e0", 0, object_key="same"),
            self._event("e8", 8, object_key="same"),
            self._event("e10", 10, object_key="same"),
            self._event("e16", 16, object_key="same"),
            self._event("x0", 0, object_key="x"),
            self._event("y0", 0, object_key="y"),
        ])
        evidence = pd.DataFrame([
            self._evidence("e0", "shared_url", "same", "a0", "b0"),
            self._evidence("e8", "shared_url", "same", "a8", "b8"),
            self._evidence("e10", "shared_url", "same", "a10", "b10"),
            self._evidence("e16", "shared_url", "same", "a16", "b16"),
            self._evidence("x0", "shared_url", "x", "ax", "bx"),
            self._evidence("y0", "shared_url", "y", "ay", "by"),
        ])
        combined, _, _ = rules.combine_events(events, evidence, timezone="UTC")
        self.assertEqual(len(combined), 4)
        self.assertEqual(sorted(combined["event_anchor_utc"].dt.second.tolist()), [0, 0, 0, 16])
        self.assertEqual(sorted(combined["pair_count"].tolist()), [1, 1, 1, 3])

    def test_same_family_overlapping_sublevels_merge(self):
        layers = ("exact_text", "near_duplicate", "exact_text_no_url")
        events = pd.DataFrame([
            self._event("t0", 0, family="same_text", layer=layers[0], object_key="text0"),
            self._event("t1", 1, family="same_text", layer=layers[1], object_key="text1"),
            self._event("t4", 4, family="same_text", layer=layers[2], object_key="text4"),
        ])
        evidence = pd.DataFrame([
            self._evidence("t0", layers[0], "text0", "ta0", "tb0"),
            self._evidence("t1", layers[1], "text1", "ta1", "tb1"),
            self._evidence("t4", layers[2], "text4", "ta0", "tb0"),
            self._evidence("t4", layers[2], "text4", "ta1", "tb1"),
        ])
        combined, _, combined_evidence = rules.combine_events(events, evidence, timezone="UTC")
        self.assertEqual(len(combined), 1)
        self.assertEqual(combined.iloc[0][["layer_count", "family_count", "pair_count"]].tolist(), [3, 1, 2])
        self.assertEqual(set(combined_evidence["source_event_id"]), {"t0", "t1", "t4"})


class FixedWindowEvidenceTests(unittest.TestCase):
    """固定锚点边界下区分事件内 pair_count 与全局帖子对去重。"""

    @staticmethod
    def _event(event_id, anchor_seconds, last_seconds, layer, object_key, pair_count):
        anchor = pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(seconds=anchor_seconds)
        last = pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(seconds=last_seconds)
        return {
            "layer": layer, "family": rules.family_for(layer), "sublayer": layer,
            "window_seconds": 60, "event_id": event_id, "source_did": "did:a",
            "target_did": "did:b", "object_key": object_key,
            "event_start_utc": anchor, "event_anchor_utc": anchor, "event_end_utc": anchor,
            "event_last_evidence_utc": last, "time_gap_seconds": 0.0, "pair_count": pair_count,
            "score": 1.0, "local_date": "2026-01-01", "phase": "main",
        }

    @staticmethod
    def _evidence(event_id, layer, object_key, post_a, post_b):
        return {
            "event_id": event_id, "layer": layer, "family": rules.family_for(layer),
            "sublayer": layer, "object_key": object_key, "post_a": post_a,
            "post_b": post_b, "score": 1.0,
        }

    def test_boundary_pair_is_retained_without_cross_window_merge(self):
        events = pd.DataFrame([
            self._event("A0", 0, 50, "exact_text", "text-a", 2),
            self._event("B50", 50, 100, "shared_url", "link-b", 2),
            self._event("C100", 100, 100, "shared_hashtag", "hashtag-c", 1),
        ])
        evidence = pd.DataFrame([
            self._evidence("A0", "exact_text", "text-a", "p0", "q0"),
            self._evidence("A0", "exact_text", "text-a", "p50", "q50"),
            self._evidence("B50", "shared_url", "link-b", "p50", "q50"),
            self._evidence("B50", "shared_url", "link-b", "p100", "q100"),
            self._evidence("C100", "shared_hashtag", "hashtag-c", "p100", "q100"),
        ])

        combined, members, combined_evidence = rules.combine_events(events, evidence, timezone="UTC")
        ordered = combined.sort_values("event_anchor_utc", kind="mergesort").reset_index(drop=True)

        self.assertEqual(len(ordered), 2)
        self.assertEqual(ordered["event_anchor_utc"].tolist(), [
            pd.Timestamp("2026-01-01T00:00:00Z"),
            pd.Timestamp("2026-01-01T00:01:40Z"),
        ])
        self.assertEqual(ordered["pair_count"].tolist(), [3, 1])
        self.assertEqual(ordered["event_last_evidence_utc"].tolist(), [
            pd.Timestamp("2026-01-01T00:01:40Z"),
            pd.Timestamp("2026-01-01T00:01:40Z"),
        ])
        self.assertTrue(ordered["event_end_utc"].eq(ordered["event_anchor_utc"]).all())
        self.assertEqual(set(ordered["local_date"]), {"2026-01-01"})
        self.assertEqual(len(combined_evidence), 5)
        self.assertEqual(set(combined_evidence["source_event_id"]), {"A0", "B50", "C100"})
        self.assertEqual(set(members["post_uri"]), {"p0", "q0", "p50", "q50", "p100", "q100"})

        global_pairs = {
            rules.canonical_post_pair(row.post_a, row.post_b)
            for row in combined_evidence.itertuples(index=False)
        }
        self.assertEqual(len(global_pairs), 3)
        self.assertEqual(int(ordered["pair_count"].sum()), 4)
        boundary_rows = combined_evidence.loc[
            combined_evidence["post_a"].eq("p100") & combined_evidence["post_b"].eq("q100")
        ]
        self.assertEqual(boundary_rows["event_id"].nunique(), 2)

    def test_reply_parent_and_root_share_uri_but_did_remains_separate(self):
        parent = "at://did:plc:target/app.bsky.feed.post/root"
        target = "did:plc:target"
        events, evidence = [], []
        for i in range(3):
            for sublayer, key in (("parent_uri",parent),("root_uri",parent),("parent_did",target)):
                event_id = f"{sublayer}-{i}"
                row = self._event(event_id,200*i,200*i,"shared_reply",key,pair_count=1)
                events.append({**row,"sublayer":sublayer})
                row = self._evidence(event_id,"shared_reply",key,f"a{i}",f"b{i}")
                evidence.append({**row,"sublayer":sublayer})
        events, evidence = pd.DataFrame(events), pd.DataFrame(evidence)
        uri_only = rules.family_edge_summary(
            events.loc[events["sublayer"].ne("parent_did")],evidence,timezone="UTC",
        ).iloc[0]
        self.assertEqual(uri_only[["event_count","distinct_objects","active_days"]].tolist(),[3,1,1])
        self.assertFalse(uri_only["passes_repeat_rule"])
        by_uri_and_did = rules.family_edge_summary(events,evidence,timezone="UTC").iloc[0]
        self.assertEqual(by_uri_and_did[["event_count","distinct_objects","active_days"]].tolist(),[3,2,1])
        self.assertTrue(by_uri_and_did["passes_repeat_rule"])


class PermutationAndPeakContractTests(unittest.TestCase):
    def test_permutation_summary_distinguishes_empty_skip_and_complete(self):
        summarize = extracted("05", {"permutation_run_summary"}, {"pd": pd})["permutation_run_summary"]
        empty_simulation = pd.DataFrame(columns=["iteration","layer","sublayer","model","T1","T2"])
        empty_tests = pd.DataFrame(columns=["layer","sublayer","model","B"])
        skipped = summarize(empty_simulation, empty_tests, [("url", "same_link")], "skip", 10)
        self.assertEqual(skipped["status"], "skipped")
        self.assertEqual(skipped["actual_B"], 0)
        self.assertFalse(skipped["p_values_available"])
        no_layers = summarize(empty_simulation, empty_tests, [], "full", 10)
        self.assertEqual(no_layers["status"], "no_testable_sublayers")
        self.assertEqual(no_layers["actual_permutations"], 0)
        simulation = pd.DataFrame({
            "iteration": [0, 1], "layer": ["url", "url"], "sublayer": ["same_link", "same_link"],
            "model": ["M3", "M3"], "T1": [1, 2], "T2": [2, 3],
        })
        tests = pd.DataFrame({"layer": ["url"], "sublayer": ["same_link"], "model": ["M3"], "B": [2]})
        complete = summarize(simulation, tests, [("url", "same_link")], "full", 10)
        self.assertEqual(complete["status"], "complete")
        self.assertEqual(complete["actual_B"], 2)
        self.assertEqual(complete["actual_permutations"], 2)
        self.assertTrue(complete["p_values_available"])

    def test_peak_objects_are_namespaced_and_limited_to_found_events(self):
        peak_objects = extracted("10", {"peak_event_objects"}, {"pd": pd})["peak_event_objects"]
        evidence = pd.DataFrame({
            "event_id": ["repeat-1", "repeat-1", "repeat-1", "repeat-2", "candidate"],
            "family": ["same_link", "same_link", "same_text", "same_link", "same_link"],
            "object_key": ["object-a", "object-a", "object-a", "object-a", "object-b"],
        })
        result = peak_objects(evidence, ["repeat-1"])
        self.assertEqual(result["object_namespace"].tolist(), ["same_link:object-a", "same_text:object-a"])
        self.assertEqual(result["event_id"].unique().tolist(), ["repeat-1"])
        one_family = peak_objects(evidence.loc[evidence["family"].eq("same_link")], ["repeat-1"])
        self.assertEqual(one_family["object_namespace"].tolist(), ["same_link:object-a"])


class CoordinationObjectIdentityContractTests(unittest.TestCase):
    """验证家族/综合重复边的同文规范对象，不执行 Notebook 或正式数据。"""

    @staticmethod
    def _event(event_id, seconds, *, family, layer, sublayer, object_key):
        anchor = pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(seconds=seconds)
        return {
            "layer": layer, "family": family, "sublayer": sublayer, "window_seconds": 60,
            "event_id": event_id, "source_did": "did:a", "target_did": "did:b",
            "object_key": object_key, "event_start_utc": anchor,
            "event_anchor_utc": anchor, "event_end_utc": anchor,
            "event_last_evidence_utc": anchor, "time_gap_seconds": 1.0, "pair_count": 1,
            "score": 1.0, "local_date": anchor.tz_convert("UTC").strftime("%Y-%m-%d"),
            "phase": "outside",
        }

    @staticmethod
    def _evidence(event_id, *, family, layer, sublayer, object_key, index):
        return {
            "event_id": event_id, "layer": layer, "family": family, "sublayer": sublayer,
            "object_key": object_key, "post_a": f"post-a-{index}",
            "post_b": f"post-b-{index}", "score": 1.0,
        }

    def _same_text_fixture(self, *, seconds=(1, 201, 401), bodies=None, include_no_url=True):
        bodies = list(bodies or ["a long identical political statement"] * 3)
        events, evidence = [], []
        for index, (second, body) in enumerate(zip(seconds, bodies)):
            full = f"{body} https://example.com"
            layers = [("exact_text", "full_text", full)]
            if include_no_url:
                layers.append(("exact_text_no_url", "url_removed", body))
            for layer, sublayer, object_key in layers:
                event_id = f"{layer}-{index}"
                events.append(self._event(
                    event_id, second, family="same_text", layer=layer,
                    sublayer=sublayer, object_key=object_key,
                ))
                evidence.append(self._evidence(
                    event_id, family="same_text", layer=layer, sublayer=sublayer,
                    object_key=object_key, index=index,
                ))
        return pd.DataFrame(events), pd.DataFrame(evidence)

    @staticmethod
    def _edge_values(result):
        return result[["event_count", "distinct_objects", "active_days", "passes_repeat_rule"]].iloc[0].tolist()

    def test_same_text_family_and_combined_collapse_full_and_url_removed_views(self):
        events, evidence = self._same_text_fixture()
        for layer in ("exact_text", "exact_text_no_url"):
            layer_result = rules.repeat_edge_summary(
                events.loc[events["layer"].eq(layer)],
                evidence=evidence.loc[evidence["layer"].eq(layer)],
                min_repeat_events=3,
            )
            self.assertEqual(self._edge_values(layer_result), [3, 1, 1, False])

        family_result = rules.family_edge_summary(events, evidence, timezone="UTC", min_repeat_events=3)
        self.assertEqual(self._edge_values(family_result), [3, 1, 1, False])

        combined, _, combined_evidence = rules.combine_events(events, evidence, timezone="UTC")
        combined_result = rules.repeat_edge_summary(
            combined, evidence=combined_evidence, min_repeat_events=3, family_level=True,
        )
        self.assertEqual(self._edge_values(combined_result), [3, 1, 1, False])
        self.assertEqual(set(combined_evidence["object_key"]), {
            "a long identical political statement",
            "a long identical political statement https://example.com",
        })
        self.assertEqual(set(combined_evidence["source_event_id"]), set(evidence["event_id"]))

    def test_independent_texts_same_day_remain_distinct(self):
        events, evidence = self._same_text_fixture(
            bodies=[
                "a long identical political statement",
                "a genuinely different political statement",
                "a long identical political statement",
            ]
        )
        result = rules.family_edge_summary(events, evidence, timezone="UTC", min_repeat_events=3)
        self.assertEqual(self._edge_values(result), [3, 2, 1, True])

    def test_same_text_across_local_dates_qualifies_by_active_days(self):
        events, evidence = self._same_text_fixture(seconds=(1, 86_401, 86_521))
        result = rules.family_edge_summary(events, evidence, timezone="UTC", min_repeat_events=3)
        self.assertEqual(self._edge_values(result), [3, 1, 2, True])

    def test_exact_text_without_no_url_view_uses_same_canonical_rule(self):
        events, evidence = self._same_text_fixture(include_no_url=False)
        result = rules.family_edge_summary(events, evidence, timezone="UTC", min_repeat_events=3)
        self.assertEqual(self._edge_values(result), [3, 1, 1, False])

    def test_two_real_urls_and_reply_uri_objects_are_not_collapsed(self):
        urls = ["https://example.com/a", "https://example.com/b", "https://example.com/a"]
        events, evidence = [], []
        for index in range(3):
            event_id = f"url-{index}"
            events.append(self._event(
                event_id, 1 + index * 200, family="same_link", layer="shared_url",
                sublayer="normalized_url", object_key=urls[0],
            ))
            for object_key in ("https://example.com/a", "https://example.com/b"):
                evidence.append(self._evidence(
                    event_id, family="same_link", layer="shared_url", sublayer="normalized_url",
                    object_key=object_key, index=index,
                ))
        result = rules.family_edge_summary(pd.DataFrame(events), pd.DataFrame(evidence), timezone="UTC")
        self.assertEqual(self._edge_values(result), [3, 2, 1, True])
        evidence_frame = pd.DataFrame(evidence)
        self.assertEqual(set(evidence_frame["object_key"]), {"https://example.com/a", "https://example.com/b"})
        for _, pair_rows in evidence_frame.groupby(["post_a", "post_b"]):
            self.assertEqual(set(pair_rows["object_key"]), {"https://example.com/a", "https://example.com/b"})
        combined, _, combined_evidence = rules.combine_events(
            pd.DataFrame(events), evidence_frame, timezone="UTC",
        )
        combined_result = rules.repeat_edge_summary(
            combined, evidence=combined_evidence, min_repeat_events=3, family_level=True,
        )
        self.assertEqual(self._edge_values(combined_result), [3, 2, 1, True])
        for _, pair_rows in combined_evidence.groupby(["post_a", "post_b"]):
            self.assertEqual(set(pair_rows["object_key"]), {"https://example.com/a", "https://example.com/b"})

        reply_events, reply_evidence = [], []
        for index in range(3):
            event_id = f"reply-{index}"
            reply_events.append(self._event(
                event_id, 1 + index * 200, family="same_reply", layer="shared_reply",
                sublayer="parent_uri", object_key="at://did:parent/post/1",
            ))
            reply_evidence.append(self._evidence(
                event_id, family="same_reply", layer="shared_reply", sublayer="parent_uri",
                object_key="at://did:parent/post/1", index=index,
            ))
        reply_result = rules.family_edge_summary(
            pd.DataFrame(reply_events), pd.DataFrame(reply_evidence), timezone="UTC",
        )
        self.assertEqual(self._edge_values(reply_result), [3, 1, 1, False])

    def test_empty_url_only_text_does_not_fallback_to_merged_event_hash(self):
        events, evidence = self._same_text_fixture(bodies=["https://example.com"] * 3)
        evidence.loc[evidence["layer"].eq("exact_text_no_url"), "object_key"] = ""
        events.loc[events["layer"].eq("exact_text_no_url"), "object_key"] = ""
        result = rules.family_edge_summary(events, evidence, timezone="UTC", min_repeat_events=3)
        self.assertEqual(self._edge_values(result), [3, 0, 1, False])

        # 无有效 exact 主证据时，仍保留可解释的 near_duplicate 代理对象。
        proxy_events = events.loc[events["layer"].eq("exact_text")].copy()
        proxy_events["layer"] = "combined"
        proxy_events["family"] = "combined"
        proxy_events["sublayer"] = "shared_post_evidence"
        proxy_evidence = evidence.loc[evidence["layer"].eq("exact_text")].copy()
        proxy_evidence["layer"] = "exact_text"
        proxy_evidence["family"] = "same_text"
        proxy_evidence = pd.concat([
            proxy_evidence,
            proxy_evidence.assign(
                layer="near_duplicate", sublayer="near_duplicate",
                object_key=[f"proxy-{i}" for i in range(len(proxy_evidence))], score=0.9,
            ),
        ], ignore_index=True)
        proxy_result = rules.repeat_edge_summary(
            proxy_events, evidence=proxy_evidence, min_repeat_events=3, family_level=True,
        )
        self.assertEqual(self._edge_values(proxy_result), [3, 3, 1, True])

    def test_family_summary_is_stable_under_row_order_and_duplicate_index_labels(self):
        events, evidence = self._same_text_fixture(
            bodies=[
                "a long identical political statement",
                "a genuinely different political statement",
                "a long identical political statement",
            ]
        )
        expected = rules.family_edge_summary(events, evidence, timezone="UTC", min_repeat_events=3)
        shuffled_events = events.sample(frac=1, random_state=23).reset_index(drop=True)
        shuffled_evidence = evidence.sample(frac=1, random_state=29)
        shuffled_evidence.index = [0] * len(shuffled_evidence)
        actual = rules.family_edge_summary(shuffled_events, shuffled_evidence, timezone="UTC", min_repeat_events=3)
        pd.testing.assert_frame_equal(expected, actual, check_dtype=False)


if __name__ == "__main__":
    unittest.main()
