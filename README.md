# Bluesky 期中实验环境

## 启动

在新的 zsh 终端中运行：

```zsh
cd bluesky-midterm-experiment
source "$HOME/.cache/bluesky-opinionlab-conda/etc/profile.d/conda.sh"
conda activate "$PWD/.conda-env"
python -m jupyterlab
```

VS Code 打开项目根目录后，使用 Python/Jupyter 扩展并选择内核 **Python (Bluesky OpinionLab)**。

## 环境恢复

基础环境从 `environment.yml` 恢复。先在项目根目录运行：

```zsh
source "$HOME/.cache/bluesky-opinionlab-conda/etc/profile.d/conda.sh"
conda env create --prefix "$PWD/.conda-env" --file environment.yml
conda activate "$PWD/.conda-env"
conda install --prefix "$PWD/.conda-env" --override-channels -c conda-forge 'pytorch=2.15.0'
python -m pip install -r requirements-pip.txt
```

本机是 Apple Silicon。PyTorch 单独使用 conda-forge 的 `pytorch=2.15.0`，已验证 MPS。这样可避免 pip wheel 与 Conda OpenMP 运行时冲突。不要再用 pip 安装另一份 torch。其他平台需按 PyTorch 官方安装选项选择对应构建。

`environment-full.yml` 包含 Conda 与 pip 环境快照，其中含 PyTorch。完整快照用于同一操作系统和架构的复现，不保证跨平台直接恢复。使用完整快照时，不要再单独安装 PyTorch 或 `requirements-pip.txt`。

## 数据

实验以 `data/raw/posts.csv` 为唯一原始输入。请在本地准备该文件。运行后的结果默认保存在本地 `outputs/` 目录。

## 实验 Notebook

主表路径默认是 `data/raw/posts.csv`。启动 JupyterLab 后选择 **Python (Bluesky OpinionLab)** 内核，从 `notebooks/` 内的 01 开始按 01–11 顺序逐单元运行。共用参数位于 `configs/experiment.json`。

[执行指南](docs/notebook_execution_guide.md) · [数据合同](docs/data_contract.md) · [课程参考复用](docs/reference_code_reuse.md) · [修复与验证记录](docs/notebook_static_check.md)
