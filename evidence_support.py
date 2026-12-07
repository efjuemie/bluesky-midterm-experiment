"""内部核验表使用的公开账号资料和原帖证据连接。"""

import pandas as pd

from experiment_support import atomic_write, csv_safe_frame


POST_EVIDENCE_COLUMNS = (
    "post_uri", "post_url", "author_did", "author_handle", "author_display_name",
    "text", "created_at_utc", "created_at_local_norm", "phase",
    "like_count", "reply_count", "repost_count", "quote_count",
    "hashtags_json", "urls_json", "author_labels_json",
    "reply_parent_uri", "reply_root_uri", "reply_parent_did", "quote_uri",
)
_PROFILE_FIELDS = (
    "author_handle", "author_display_name", "profile_url", "profile_source_status",
)
_PAIR_OBJECT_LAYERS = {"near_duplicate", "semantic", "hashtag_jaccard"}


def build_account_profiles(posts):
    """按清洗后帖子取最近的同一行账号资料，并保留首个有效注册时间。"""
    columns = ["author_did", "post_uri", "created_at_utc", "author_handle",
               "author_display_name", "author_created_at_norm"]
    valid_did = posts["author_did"].astype("string").str.strip().ne("").fillna(False)
    observed = posts.loc[valid_did, columns].copy()
    for field in ("author_handle", "author_display_name"):
        observed[field] = observed[field].where(
            observed[field].astype("string").str.strip().ne("").fillna(False)
        )
    order = ["created_at_utc", "post_uri"]
    latest = (
        observed.sort_values(order, kind="stable", na_position="first")
        .drop_duplicates("author_did", keep="last")
        .loc[:, ["author_did", "author_handle", "author_display_name", "post_uri", "created_at_utc"]]
        .rename(columns={"post_uri": "profile_snapshot_post_uri", "created_at_utc": "profile_snapshot_post_at"})
    )
    registration = (
        observed.dropna(subset=["author_created_at_norm"]).sort_values(order, kind="stable")
        .drop_duplicates("author_did").set_index("author_did")["author_created_at_norm"]
    )
    latest["author_created_at"] = latest["author_did"].map(registration)
    latest["profile_url"] = "https://bsky.app/profile/" + latest["author_did"].astype("string")
    latest["profile_source_status"] = "observed"
    counts = observed.groupby("author_did").agg(
        first_observed_post_utc=("created_at_utc", "min"),
        last_observed_post_utc=("created_at_utc", "max"),
        observed_posts=("post_uri", "nunique"),
    )
    return latest.merge(counts, on="author_did", validate="one_to_one").sort_values(
        "author_did", ignore_index=True
    )


def attach_account_profiles(frame, profiles, did_col="author_did", prefix=""):
    """仅追加展示列，保留原 DID 与可能来自帖子的原资料列。"""
    fields = {field: prefix + field.removeprefix("author_") if prefix else field
              for field in _PROFILE_FIELDS}
    requested = {old: new for old, new in fields.items() if new not in frame.columns}
    lookup = profiles.loc[:, ["author_did", *requested]].rename(
        columns={"author_did": did_col, **requested}
    )
    result = frame.merge(lookup, on=did_col, how="left", validate="many_to_one")
    status = fields["profile_source_status"]
    result[status] = result[status].fillna("not_observed").where(result[did_col].notna())
    return result


def account_labels(profiles):
    """优先使用 Handle，重复 Handle 另附完整 DID。外部账号由调用方显示 DID。"""
    handles = profiles["author_handle"].astype("string")
    normalized = handles.str.casefold()
    duplicates = normalized.notna() & normalized.duplicated(keep=False)
    dids = profiles["author_did"].astype("string")
    labels = handles.mask(duplicates, handles + " (" + dids + ")").fillna(dids)
    return dict(zip(dids, labels))


def attach_post_evidence(frame, posts, uri_col="post_uri", prefix=""):
    """按唯一帖子 URI 补充实际正文和资料，不改变事件/帖子对等原表粒度。"""
    fields = {field: prefix + field for field in POST_EVIDENCE_COLUMNS
              if field != "post_uri" and prefix + field not in frame.columns}
    columns = ["post_uri", *[field for field in fields if field in posts.columns]]
    lookup = posts.loc[:, columns].rename(columns={"post_uri": uri_col, **fields})
    result = frame.merge(lookup, on=uri_col, how="left", validate="many_to_one")
    for field in fields.values():
        if field not in result:
            result[field] = pd.NA
    return result


def attach_object_evidence(frame, posts):
    """规范对象保留原值；相似配对保留两篇帖子的证据。"""
    columns = ["post_uri", "text", "post_url", "author_did", "created_at_utc",
               "hashtags_json", "urls_json"]
    result = frame.copy()
    for side in ("post_a", "post_b"):
        result = result.merge(
            posts.loc[:, columns].rename(columns={
                column: side if column == "post_uri" else f"{side}_{column}" for column in columns
            }),
            on=side, how="left", validate="many_to_one",
        )
    result["object_value"] = result["object_key"].where(~result["layer"].isin(_PAIR_OBJECT_LAYERS))
    return result


def export_query_csv(ctx, query, connection, filename, parameters=None, *, with_count=False):
    """按小批写一个 UTF-8 BOM CSV，沿用 ctx.table 的转义防护。"""
    row_count = 0

    def write(temp):
        nonlocal row_count
        cursor = connection.execute(query) if parameters is None else connection.execute(query, parameters)
        header = True
        with temp.open("w", encoding="utf-8-sig", newline="") as output:
            while True:
                block = cursor.fetch_df_chunk(32)
                if header or not block.empty:
                    csv_safe_frame(block).to_csv(output, index=False, header=header)
                    header = False
                    row_count += len(block)
                if block.empty:
                    break

    path = ctx.record(atomic_write(ctx.tables / filename, write))
    return (path, row_count) if with_count else path
