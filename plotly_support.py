"""07 号 Notebook 的 BERTopic Plotly 展示层中文化。"""

import re

from plot_support import PLOTLY_FONT_FAMILY


_KIND_BY_FILENAME = {
    "topic_word_chart.html": "barchart",
    "topic_hierarchy.html": "hierarchy",
    "topic_distance.html": "heatmap",
}


def localize_plotly_figure(fig, kind, *, plot_font=None):
    """只更新 BERTopic 图的标题、轴、提示文字与字体，不改 trace 数据。"""
    kind = _KIND_BY_FILENAME.get(kind, kind)
    font_families = ([plot_font] if plot_font else []) + PLOTLY_FONT_FAMILY.split(", ")
    font_stack = ", ".join(dict.fromkeys(font_families))
    fig.update_layout(
        font=dict(family=font_stack),
        hoverlabel=dict(font=dict(family=font_stack)),
    )

    if kind == "barchart":
        fig.update_layout(
            title_text="主题代表词及其权重",
            width=max(fig.layout.width or 0, 360 * min(4, len(fig.data))),
        )
        fig.for_each_xaxis(lambda axis: axis.update(title_text="主题词权重", automargin=True))
        fig.for_each_yaxis(lambda axis: axis.update(title_text="主题词", automargin=True))
        for annotation in fig.layout.annotations or []:
            match = re.fullmatch(r"Topic\s+(-?\d+)", annotation.text or "")
            if match:
                annotation.text = f"主题 {match.group(1)}"
        fig.update_traces(
            hovertemplate="主题词：%{y}<br>主题词权重：%{x}<extra></extra>",
            selector=dict(type="bar"),
        )
    elif kind == "hierarchy":
        fig.update_layout(title_text="主题层次关系")
        fig.update_xaxes(title_text="聚类距离（Ward）")
        fig.update_yaxes(title_text="主题编号与代表词")
        # BERTopic 0.17.4 的当前 builder 以空 text hoverinfo 输出 dendrogram 线段。
        # 用距离坐标提供中文提示；y 位置是绘图布局坐标，不当作主题编号展示。
        fig.update_traces(
            hovertemplate="聚类距离（Ward）：%{x}<extra></extra>",
            selector=dict(type="scatter"),
        )
    elif kind == "heatmap":
        fig.update_layout(title_text="主题相似度矩阵", legend_title_text="主题")
        fig.update_xaxes(title_text="主题编号与代表词")
        fig.update_yaxes(title_text="主题编号与代表词")
        fig.update_coloraxes(colorbar_title_text="相似度")
        fig.update_traces(
            hovertemplate="横轴主题：%{x}<br>纵轴主题：%{y}<br>相似度：%{z}<extra></extra>",
            selector=dict(type="heatmap"),
        )
    else:
        raise ValueError(f"未知的 BERTopic 图表类型: {kind}")

    return fig
