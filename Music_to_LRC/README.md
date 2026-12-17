# Music to LRC Generator

输入本地 MP3 音乐，调用通义千问 ASR 获取字符级时间戳，按局部词间停顿自动切分歌词句，输出同名 `.lrc` 字幕文件。

![徽标](徽标.png)



## 环境准备（Anaconda + Python 3.13）

> Python 3.13 移除了标准库 `audioop`，因此必须安装社区维护的 `pydub-lts` 替代原版 `pydub`。

1. 安装 Anaconda 或 Miniconda，打开 **Anaconda Prompt**（或已初始化 conda 的终端）。
2. 创建并激活 Python 3.13 环境：

```bash
conda create -n music-lrc python=3.13 -y
conda activate music-lrc
```

3. 安装 `ffmpeg`（`pydub` 解码 MP3 必需，用 conda-forge 安装可免去手动配 PATH）：

bash

```bash
conda install -c conda-forge ffmpeg -y
```

4. 安装 Python 依赖：

```bash
pip install -r requirements.txt
```



## 配置 API Key

脚本顶部配置区默认 `API_KEY = ""`，请填入在阿里云百炼平台配置的 API Key，或改为从环境变量读取：

```python
API_KEY = os.environ.get("DASHSCOPE_API_KEY", "")
```



对应设置环境变量：

```bash
# Anaconda Prompt / CMD
set DASHSCOPE_API_KEY=sk-你的Key
# PowerShell
$env:DASHSCOPE_API_KEY="sk-你的Key"
# macOS / Linux
export DASHSCOPE_API_KEY="sk-你的Key"
```



*注意：2027年3月1日及以后Qwen-Audio-3.1-ASR-Flash-Message和其他很多大模型都将下架，可能会更换新的版本，到时候使用的时候请更换`MODEL`变量的值。*



## 运行

bash

```
python generate_music_lrc.py -m 歌曲.mp3
```



不传参数时默认读取 `酌酒醉长安-七叔叶泽浩.mp3`：

bash

```
python generate_music_lrc.py
```

生成结果：同目录下 `歌曲名.lrc`。



## 参数说明

### 命令行参数

| 参数           | 简写 | 默认值                      | 说明          |
| :------------- | :--- | :-------------------------- | :------------ |
| `--music_file` | `-m` | `酌酒醉长安-七叔叶泽浩.mp3` | 输入 MP3 路径 |



### 脚本内可调配置

| 变量              | 默认值                                                       | 说明                                                       |
| :---------------- | :----------------------------------------------------------- | :--------------------------------------------------------- |
| `MODEL`           | `qwen-audio-3.1-asr-flash-message`                           | 流式 ASR 模型                                              |
| `WS_URL`          | `wss://cn-beijing.maas.qianwenaiapi.com/api-ws/v1/inference` | WebSocket 地址                                             |
| `GAP_RATIO`       | `2.0`                                                        | 句间停顿阈值倍数：`当前间隔 ≥ 局部基准 × GAP_RATIO` 时断句 |
| `MIN_GAP_SECONDS` | `0.3`                                                        | 断句绝对最小间隔（秒），防抖                               |
| `LOCAL_WINDOW`    | `11`                                                         | 局部统计窗口大小；若为偶数会自动加 1 保证对称              |
| `CACHE_DIR`       | `cached_results`                                             | ASR 原始结果缓存目录                                       |



### 切分调参建议

- 切分过碎（一句被拆多行）：调大 `GAP_RATIO` 或 `MIN_GAP_SECONDS`
- 切分过粘（两句连一行）：调小 `GAP_RATIO` 或 `MIN_GAP_SECONDS`
- 节奏忽快忽慢：适当调大 `LOCAL_WINDOW`



## 缓存机制

音频会先转为 16kHz 单声道 WAV，并用其 SHA-256 哈希作为缓存键，结果保存在 `cached_results/<sha256>_Qwen_ASR_Recognition.json`。同一音频重复运行会直接复用缓存，不再消耗 API 额度。



## 输出格式

标准 LRC，时间戳精确到百分秒：

text

```txt
[00:12.34]第一句歌词
[00:16.80]第二句歌词
```