# openpi-env：openpi 训练环境镜像

镜像里只有运行 openpi 所需的环境：Python 3.11.17、uv 和 openpi 的全部依赖，**不含 openpi 代码**。代码留在宿主机上，运行时挂载到容器的 `/app`，由镜像里的 Python 环境执行。改代码、改配置、改运行参数都不需要重建镜像。

下文 `/path/to/openpi` 指宿主机上 openpi 代码的路径，`/path/to/outputs` 指存放训练输出的目录；`scripts/run.sh` 等命令在本仓库（`openpi-env/`）根目录执行。

## 快速开始（简要指导）

1. 把我们提供的 U 盘中的 `training/` 目录拷到本机磁盘空间充足的位置（训练输出默认写到其中的 `outputs/`）。openpi 代码与本仓库已放在同一级目录：

   ```text
   training/
   ├── openpi/                  # openpi 代码
   ├── openpi-env/              # 本仓库，镜像归档在 dist/ 下
   ├── base_model.tar           # 预训练权重（π₀、π₀.₅）和 tokenizer，放置方法见 4.2 节
   └── base_model.tar.sha256
   ```

2. 在 `openpi-env/dist/` 下（镜像归档 `openpi-env_v0.1.0.tar.gz` 和 `openpi-env_v0.1.0.tar.gz.sha256` 所在目录）运行以下命令校验并加载（见第 2 节）：

   ```bash
   sha256sum -c openpi-env_v0.1.0.tar.gz.sha256
   docker load -i openpi-env_v0.1.0.tar.gz
   ```

3. 回到 `openpi-env/` 目录，运行以下命令进行冒烟测试，应输出类似 `[CudaDevice(id=0)] /app/src/openpi/__init__.py` 的结果（多卡时列出多个 `CudaDevice`；openpi 与本仓库在同一级目录时可以省略 `OPENPI_DIR`）：

   ```bash
   OPENPI_DIR=/path/to/openpi scripts/run.sh python -c "import jax, openpi; print(jax.devices(), openpi.__file__)"
   ```

4. 开始训练：先跑 4.1 的冒烟训练确认 GPU 训练能跑通，再按 4.2 训练 TeleAvatar 配置（π₀ 或 π₀.₅）。

## 1. 前置条件

- Linux x86_64，NVIDIA 驱动 ≥ 525，Docker ≥ 23，并安装 nvidia-container-toolkit（`docker run --gpus all` 可用）；磁盘：镜像加载后约占 14.1 GB，归档文件另占 4.42 GB，预训练权重放置后约占 24.5 GB（解压过程中 `base_model.tar` 本身另占 24.5 GB）。
- 下载预训练权重和 tokenizer（已按 4.2 节放好时不需要）、上传 wandb 等需要联网，经代理上网的机器见第 6 节第 3 条。

## 2. 加载镜像

```bash
# 在归档所在目录执行
sha256sum -c openpi-env_v0.1.0.tar.gz.sha256    # 应输出 openpi-env_v0.1.0.tar.gz: OK
docker load -i openpi-env_v0.1.0.tar.gz          # Loaded image: openpi-env:v0.1.0 和 openpi-env:latest
docker image inspect --format '{{.Id}}' openpi-env:v0.1.0
docker image inspect --format '{{index .Config.Labels "openpi.commit"}}' openpi-env:v0.1.0   # 应输出 5631db9c…
docker run --rm --gpus all --entrypoint nvidia-smi openpi-env:v0.1.0 -L   # 容器里能看到 GPU
```

## 3. 运行

### 3.1 用 scripts/run.sh（推荐）

```bash
OPENPI_DIR=/path/to/openpi scripts/run.sh python -c "import jax, openpi; print(jax.devices(), openpi.__file__)"
OPENPI_DIR=/path/to/openpi scripts/run.sh     # 不带命令：进入容器里的 bash
```

`run.sh`脚本会把代码挂到 `/app`（也是工作目录），把输出目录挂到 `/outputs`，再挂上两个缓存目录，然后在容器里执行给定的命令。`python` 和 `uv run` 用的都是镜像里的 `/opt/venv`。

| 环境变量 | 默认值 | 作用 |
| --- | --- | --- |
| `OPENPI_DIR` | `../openpi`（与本仓库同级） | 宿主机代码目录，挂到 `/app` |
| `OUTPUT_DIR` | `../outputs`（不存在时自动创建） | 训练输出目录，挂到 `/outputs`；wandb 的本地文件也写到这里 |
| `OPENPI_DATA_HOME` | `~/.cache/openpi` | openpi 资产缓存（预训练权重、tokenizer 等），挂到 `/openpi_assets` |
| `HF_HOME` | `~/.cache/huggingface` | HuggingFace 缓存，挂到 `/hf_home` |
| `GPUS` | `all` | `--gpus` 的值；没有 GPU 时设为 `none` |
| `SHM_SIZE` | `8g` | 共享内存，dataloader 多进程需要 |
| `XLA_PYTHON_CLIENT_MEM_FRACTION` | `0.9` | JAX 预分配的显存占比，与 openpi README 一致 |
| `PROXY` | `0` | 设为 `1` 时使用 host 网络，并透传宿主机的 `HTTPS_PROXY`、`HTTP_PROXY`、`NO_PROXY`；只在经代理上网的机器上使用 |
| `RUN_AS_USER` | `0` | 设为 `1` 时以宿主机当前用户运行，见第 6 节第 2 条 |
| `DOCKER_RUN_EXTRA` | 空 | 追加给 `docker run` 的参数，例如挂载数据集 `-v /data/lerobot:/data/lerobot`；限制见第 6 节第 4 条 |
| `WANDB_API_KEY` | — | 宿主机设置了就透传进容器 |

### 3.2 等价的 docker run

不用 `run.sh` 时，下面的命令与3.1中的命令等价，该命令会运行环境自检，临时启动一个容器，把 GPU、代码目录和缓存都接进去，只执行一次 import 验证，打印结果后立即销毁容器。

宿主机上的相关目录请先 `mkdir -p`相关目录，否则 docker 会以 root 身份创建这些目录，之后非root无法写入，例如`mkdir -p ~/.cache/openpi ~/.cache/huggingface`

```bash
docker run --rm --init --gpus all --shm-size=8g -v /path/to/openpi:/app \
  -v /path/to/outputs:/outputs -e WANDB_DIR=/outputs -v ~/.cache/openpi:/openpi_assets \
  -v ~/.cache/huggingface:/hf_home -e HF_HOME=/hf_home -e XLA_PYTHON_CLIENT_MEM_FRACTION=0.9 \
  openpi-env:v0.1.0 python -c "import jax, openpi; print(jax.devices(), openpi.__file__)"
```

进入交互 bash 时使用 `-it`，并把最后的命令换成 `bash`。

**代码必须挂到 `/app`**（镜像里的 `PYTHONPATH` 固定指向 `/app/src`），训练输出必须写到单独挂载的 `/outputs`。

## 4. 训练

### 4.1 冒烟训练

debug 配置使用假数据和 dummy 模型，不需要数据集和网络，用来确认 GPU 训练能跑通，执行下面的命令来测试环境、代码是否正常：

```bash
OPENPI_DIR=/path/to/openpi OUTPUT_DIR=/path/to/outputs \
  scripts/run.sh uv run scripts/train.py debug --exp-name smoke --overwrite \
  --checkpoint-base-dir /outputs/checkpoints --num-workers 2
```

- 成功时最后一条进度是 `Progress on: 10.0it/10.0it`，checkpoint 在 `/path/to/outputs/checkpoints/debug/smoke/9/`（约 3 GB）。

### 4.2 训练 TeleAvatar 配置

整体流程与 openpi README 相同，可以详细阅读openpi README来了解如何进行训练配置。具体来讲，本docker训练环境只是命令前加 `scripts/run.sh`，输出写到 `/outputs`。

使用π₀ 与 π₀.₅ 的流程是相同的：基础权重（`pi0_base` / `pi05_base`）已写在各配置的 `weight_loader` 里，训练时先在缓存目录 `OPENPI_DATA_HOME`（默认 `~/.cache/openpi`）中按固定路径查找，找不到才会联网从 `gs://openpi-assets` 下载，速度较慢；训练开始之前，两者都要先用自己的配置名计算归一化统计。

**放置预训练权重（只需一次）：** 我们提供的 `base_model.tar`（约 24.5 GB）里有 `pi05_base`、`pi0_base` 和 tokenizer，需要放到缓存目录中代码查找的位置，放错位置会被当作没有缓存而重新下载。在 `base_model.tar` 所在目录执行：

```bash
sha256sum -c base_model.tar.sha256                  # 应输出 base_model.tar: OK
mkdir -p ~/.cache/openpi/openpi-assets/checkpoints ~/.cache/openpi/big_vision
tar -xf base_model.tar -C ~/.cache/openpi           # 解压到 ~/.cache/openpi/base_model/
cd ~/.cache/openpi
mv base_model/pi05_base base_model/pi0_base openpi-assets/checkpoints/
mv base_model/big_vision/paligemma_tokenizer.model big_vision/
rmdir base_model/big_vision base_model
ls openpi-assets/checkpoints/pi05_base/params big_vision/paligemma_tokenizer.model   # 能列出即放置成功
```

- 设置了其他 `OPENPI_DATA_HOME` 时，把上面的 `~/.cache/openpi` 换成该目录。
- **不要用软链接指向缓存目录以外的位置**：容器只挂载缓存目录本身，指向外部的链接在容器里会失效。系统盘空间不够时，直接把 `OPENPI_DATA_HOME` 设到大容量磁盘上的目录，再按上面的步骤放置。

下面以 `pi05_teleavatar_v2` 为例：先在 shell 里执行命令 `CONFIG=pi05_teleavatar_v2`（用其他配置时换成下表中的配置名，例如 `pi0_teleavatar_v2`），下面三步的命令都会用到这个变量。`src/openpi/training/config.py` 中 TeleAvatar V2 可用的配置如下：

| | π₀.₅ 全量微调 | π₀ 全量微调 | π₀ LoRA（低显存） | RTC 训练 | π₀.₅ 带底盘 |
| --- | --- | --- | --- | --- | --- |
| 配置名 | `pi05_teleavatar_v2` | `pi0_teleavatar_v2` | `pi0_teleavatar_v2_low_mem_finetune` | `pi0_teleavatar_v2_rtc`、`pi05_teleavatar_v2_rtc` | `pi05_teleavatar_v2_chassis` |
| 说明 | 默认选择，基础权重 `pi05_base`，学习率与 EMA 参数单独设置（峰值 5e-5、EMA 0.999）；显存 > 70 GB（A100 80GB / H100） | 基础权重 `pi0_base`；显存量级同 π₀.₅ 全量 | 冻结主干、关闭 EMA、batch 16；显存 > 22 GB | 全量微调加 RTC 动作条件训练，部署时配合 `--rtc.mode=TRAINED`；显存量级同全量 | 在 π₀.₅ 全量微调的基础上加底盘速度 `[vx, vy, wz]`，共输出 19 维动作，同时带 RTC 训练；**数据集的 action 必须是 76 维（含底盘）**，否则报错；部署时服务端用同名配置、客户端加 `--enable-chassis`；显存量级同全量 |

1. 在宿主机上修改 openpi 代码：把 `src/openpi/training/config.py` 中该配置的 `repo_id` 改为数据集的绝对路径，例如 `/data/lerobot/teleavatar_v2_pick_place`，改完直接生效。推荐这里使用绝对路径。
2. 计算归一化统计。`norm_stats.json` 会写进数据集目录，所以数据集要按**相同路径**、以可写方式挂进容器：

   ```bash
   OPENPI_DIR=/path/to/openpi OUTPUT_DIR=/path/to/outputs DOCKER_RUN_EXTRA="-v /data/lerobot:/data/lerobot" \
     scripts/run.sh uv run scripts/compute_norm_stats.py --config-name $CONFIG
   ```

3. 开始训练，运行以下命令，checkpoint 会写到 `/path/to/outputs/checkpoints/<配置名>/my_exp/<step>/`：

   ```bash
   OPENPI_DIR=/path/to/openpi OUTPUT_DIR=/path/to/outputs XLA_PYTHON_CLIENT_MEM_FRACTION=0.9 \
   WANDB_API_KEY=你的key DOCKER_RUN_EXTRA="-v /data/lerobot:/data/lerobot" \
     scripts/run.sh uv run scripts/train.py $CONFIG --exp-name my_exp \
     --checkpoint-base-dir /outputs/checkpoints
   ```

   - 已按上文放好 `base_model` 时，tokenizer 和预训练权重直接从缓存读取，不会下载。没放好时，第一次计算统计量时会下载 tokenizer，第一次训练时还会从 `gs://openpi-assets` 下载对应的预训练权重，都缓存到 `OPENPI_DATA_HOME`（默认 `~/.cache/openpi`）；HuggingFace 的下载缓存在 `HF_HOME`（默认 `~/.cache/huggingface`），之后不再重复下载。经代理上网的机器需要下载时，第 2、3 步命令前都要加 `PROXY=1`。
   - wandb：这些配置默认开启wandb，设置 `WANDB_API_KEY` 即可上传你的训练过程；不需要启动时使用 `--no-wandb-enabled`。wandb 的本地文件会写到 `/path/to/outputs/wandb/`。
   - `--batch-size`、`--num-train-steps`、`--num-workers`（dataloader 进程数，默认 32，可按机器的 CPU 和内存调整）等参数直接加在命令末尾即可生效。

## 5. 修改代码、配置和参数后如何生效

| 修改内容 | 如何生效 |
| --- | --- |
| 源码（`src/openpi/`、`scripts/train.py` 等）、训练配置 `src/openpi/training/config.py` | 下次 `docker run`（或 `run.sh`）即生效 |
| 命令行参数（`--batch-size` 等）、环境变量（如 `XLA_PYTHON_CLIENT_MEM_FRACTION`） | 下次 `docker run` 即生效（`run.sh` 只透传 `XLA_PYTHON_CLIENT_MEM_FRACTION`、`WANDB_API_KEY`（以及 `PROXY=1` 时的代理变量），其他变量用 `DOCKER_RUN_EXTRA="-e 名称=值"`；直接 `docker run` 时用 `-e`） |
| PyTorch 补丁 `src/openpi/models_pytorch/transformers_replace/` | 下次 `docker run` 即生效（容器启动时自动复制进镜像里的 transformers） |
| 依赖 `pyproject.toml` / `uv.lock` | **不会生效**，需要重建镜像 |

## 6. 注意事项

1. **Docker中代码挂载到 `/app`，输出写到 `/outputs`。** 训练时一定要传参数 `--checkpoint-base-dir /outputs/checkpoints`。否则 checkpoint 会写到 `/app/checkpoints`，也就是宿主机的代码目录，而且被 openpi 的 `.gitignore` 忽略，`git status` 会看不到它。
2. **root 与 `RUN_AS_USER=1`。** 默认指令以 root 运行，写到挂载目录（输出、缓存、数据集）的文件都是 root权限。你可以使用 `docker run --rm -v /path/to/outputs:/w --entrypoint chown openpi-env:v0.1.0 -R $(id -u):$(id -g) /w` 把归属改回非Root用户（当前用户）。`RUN_AS_USER=1` 以宿主机当前用户运行，输出直接归当前用户，但这样会导致 transformers 的补丁无法加载，**PyTorch 模型不可用**（JAX 则不受影响，一般训练都是用JAX，可以无视）。此外，root 写过的输出目录和缓存目录不能直接给 `RUN_AS_USER=1` 继续用，会报 `PermissionError`：需要先用上面的命令改回归属，或者另设 `OUTPUT_DIR`、`OPENPI_DATA_HOME`、`HF_HOME`路径。
3. **联网。** 下载预训练权重、上传 wandb 等需要联网。只有经代理上网的机器才需要在命令前加 `PROXY=1`（宿主机要设置 `HTTPS_PROXY`）；能直连外网的机器不要加。忘加 `PROXY=1` 时，训练会在 wandb 初始化处等待约 90 秒后报超时但不退出，看起来像卡住：按 Ctrl+C 退出，加上 `PROXY=1` 后重新运行。
4. **`DOCKER_RUN_EXTRA` 按空白切分，并且会做通配符展开。** 参数值里不要含空格或 `*`、`?`、`[`；需要这类参数时直接用 3.2 的 `docker run`。
5. **不要关闭 `UV_NO_SYNC`**（镜像默认 `UV_NO_SYNC=1`），也不要在容器里执行 `uv sync` 或 `pip install`。关掉后 `uv run` 会尝试联网重新安装。依赖有变化时请改用新版镜像。
6. **多卡与数据集路径。** 容器默认能看到全部 GPU（`GPUS=all`），openpi 会自动在所有可见 GPU 上做数据并行（batch size 需能被 GPU 数整除）；单卡显存不够时可加 `--fsdp-devices <GPU数>`（见 openpi 的 `README_openpi.md`）；不支持多机训练。数据集目录用 `DOCKER_RUN_EXTRA` 按相同路径挂进容器，并与 `config.py` 中的 `repo_id` 一致。

## 7. 版本信息

| 项 | 值 |
| --- | --- |
| 镜像 | `openpi-env:v0.1.0`（与 `openpi-env:latest` 是同一个镜像） |
| openpi commit | `5631db9`（`5631db9c342a785b1f9069a2cb92b121780fec52`） |
| Python / uv | Python 3.11.17（venv 在 `/opt/venv`），uv 0.13.5 |
| 主要依赖 | jax 0.5.3（CUDA 12），flax 0.10.2，torch 2.7.1+cu126，transformers 4.53.2 |
