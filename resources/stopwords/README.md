# 英文停用词

基础文件是 NLTK 官方语料包中的原始英文表。官方下载地址、实际使用的 GitHub Contents API、包版本、时间、校验值和上游许可说明见 `source.json` 与 `nltk_upstream_readme.txt`。

主题词表示使用基础词、可选技术词和可选研究词，再扣除保护词。英文缩写中的否定成分统一处理。默认不移除 `amp`，除非实验配置针对已确认的技术残留启用该选项。英文基础表仅用于英文词袋。原文、文本匹配、语义向量、情感及立场分析保留原有词项。

[NLTK 官方数据仓库](https://github.com/nltk/nltk_data) · [NLTK 官方教材](https://www.nltk.org/book/ch02) · [scikit-learn 停用词使用说明](https://scikit-learn.org/stable/modules/feature_extraction.html#using-stop-words)
