#!/usr/bin/env python3
"""
generate_music_lrc.py
输入: 本地 MP3 文件
输出: 同名 .lrc 文件，按局部词间间隔切分歌词句

依赖: pip install dashscope pydub-lts
环境变量:
  DASHSCOPE_API_KEY  必填

命令行运行示例
python generate_music_lrc.py 本地音乐.mp3

"""
import os
import sys
import json
import wave
import hashlib
import numpy as np
from pathlib import Path
from typing import List, Dict, Tuple
from argparse import ArgumentParser

import dashscope
from dashscope.audio.asr import Recognition
from pydub import AudioSegment

# ---------- 配置区 ----------
API_KEY = "请填写你在百炼平台的大模型API钥匙"
MODEL = "qwen-audio-3.1-asr-flash-message"
WS_URL = "wss://cn-beijing.maas.qianwenaiapi.com/api-ws/v1/inference"

# 句间切分参数（仅局部基准）
GAP_RATIO = 2.0
MIN_GAP_SECONDS = 0.3
LOCAL_WINDOW = 11

# API识别缓存目录
CACHE_DIR="cached_results"


def convert_to_wav(mp3_path: str) -> str:
    """用 pydub 将 MP3 转为 16kHz 单声道 16bit WAV，返回临时 wav 路径。"""
    wav_path = str(Path(mp3_path).with_suffix(".asr16k.wav"))
    seg = (
        AudioSegment.from_file(mp3_path)
        .set_frame_rate(16000)
        .set_channels(1)
        .set_sample_width(2)
    )
    seg.export(wav_path, format="wav")
    return wav_path


# ---------- ① 使用原生 Recognition 类获取词级时间戳 ----------
def transcribe_to_words(wav_path: str) -> List[Dict]:
    """
    调用 dashscope 的 Recognition 类，迭代 results() 收集所有最终句子的词级时间戳。
    返回扁平化的词列表: [{"text": str, "start": float, "end": float}, ...]
    """
    # 使用流式接口，通过 results() 迭代所有识别结果帧
    words: List[Dict] = []


    sentences=[]
    # 缓存机制
    music_name=wav_path.split(".")[0]
    # 使用文件名称作为缓存键
    # cache_file=os.path.join(CACHE_DIR,music_name+"_Qwen_ASR_Recognition.json")
    # 使用哈希映射作为缓存键（太推荐了！）
    cache_file=os.path.join(CACHE_DIR,file_sha256(wav_path)+"_Qwen_ASR_Recognition.json")
    if os.path.isfile(cache_file):
        print("检测到缓存，直接读取缓存并生成字幕......")
        with open(cache_file,"r",encoding="utf-8") as f:
            storage=json.load(f)
            sentences=storage.get("sentences",[])
    else:
        print("未检测到缓存......该音乐未调用Qwen-ASR模型转写过。现在开始调用API......")
        dashscope.api_key = API_KEY
        dashscope.base_websocket_api_url = WS_URL

        recognition = Recognition(
            model=MODEL,
            format="wav",
            sample_rate=16000,
            callback=None
        )

        result = recognition.call(wav_path)
        if result.status_code != 200:
            raise RuntimeError(f"识别失败: {result.message}")
        sentences = result.get_sentence()
        # 写入缓存
        with open(cache_file,"w",encoding="utf-8") as f:
            json.dump({"sentences":sentences},f)

    for sentence in sentences:
        words_rec=sentence.get("words",[])
        for w in words_rec:
            text = w.get("text","").strip()
            punc=w.get("punctuation","").strip()
            if not text:
                continue
            words.append({
                "text": text+punc,
                "start": (w.get("begin_time")) / 1000.0,
                "end": (w.get("end_time")) / 1000.0,
            })


    words.sort(key=lambda x: (x["start"], x["end"]))
    # 去重
    seen = set()
    deduped = []
    for w in words:
        key = (round(w["start"], 2), round(w["end"], 2), w["text"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(w)
    return deduped


# ---------- ② 按局部词间间隔单次切分歌词句 ----------
def _join_texts(texts: List[str]) -> str:
    out = ""
    for t in texts:
        if not out:
            out = t
        elif (out[-1].isascii() and out[-1].isalnum()
              and t and t[0].isascii() and t[0].isalnum()):
            out += " " + t
        else:
            out += t
    return out.strip()


def split_by_gaps(words: List[Dict]) -> List[Tuple[float, str]]:
    if not words:
        return []

    gaps = []
    for i in range(len(words) - 1):
        # 使用字符开头作为检测，而非结尾，因为如果出现最后一个字拖长音的情况，很有可能拖长音的字符被匹配到下一句
        # 如果歌词节奏忽快忽慢，这种办法不适合检测，可能要引入基于语义的切分办法
        g = words[i + 1]["start"] - words[i]["start"]
        gaps.append(max(g, 0.0))

    if gaps:
        print("Statistics of character time gaps")
        print(f"{[f'{np.percentile(gaps,i):4.2f}s' for i in range(0,101,25)]}")

    lines: List[Tuple[float, str]] = []
    buf_start = words[0]["start"]
    buf_text = [words[0]["text"]]

    for i, g in enumerate(gaps):
        lower = max(0, i - LOCAL_WINDOW//2)
        upper=min(len(gaps)-1,i+LOCAL_WINDOW//2)
        local = gaps[lower:upper+1]

        if local:
            ls = sorted(local)
            local_base = ls[len(ls) // 2]
            threshold = max(MIN_GAP_SECONDS, local_base * GAP_RATIO)
        else:
            threshold = MIN_GAP_SECONDS

        if g >= threshold:
            lines.append((buf_start, _join_texts(buf_text)))
            buf_start = words[i + 1]["start"]
            buf_text = [words[i + 1]["text"]]
        else:
            buf_text.append(words[i + 1]["text"])

    if buf_text:
        lines.append((buf_start, _join_texts(buf_text)))

    return lines


# ---------- ③ LRC 输出 ----------
def fmt(sec: float) -> str:
    total_cs = int(round(sec * 100))
    minutes, rem = divmod(total_cs, 6000)
    seconds, cs = divmod(rem, 100)
    return f"[{minutes:02d}:{seconds:02d}.{cs:02d}]"


def write_lrc(lines: List[Tuple[float, str]], path: str):
    content = "\n".join(f"{fmt(s)}{t}" for s, t in lines)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"已生成: {path}")


# ---------- 主入口 ----------
def main():
    parser=ArgumentParser()
    parser.add_argument("--music_file","-m",type=str,default="酌酒醉长安-七叔叶泽浩.mp3")
    args=parser.parse_args()

    if not API_KEY:
        raise RuntimeError("请设置环境变量 DASHSCOPE_API_KEY")
    global LOCAL_WINDOW
    if LOCAL_WINDOW % 2==0:
        LOCAL_WINDOW+=1
        print(f"Local window adjusted to {LOCAL_WINDOW}")

    mp3_path = args.music_file
    if not os.path.exists(mp3_path):
        raise FileNotFoundError(mp3_path)

    os.makedirs(CACHE_DIR,exist_ok=True)
    print("① 转换音频为 16kHz 单声道 WAV ...")
    wav_path = convert_to_wav(mp3_path)

    try:
        print("② 使用 dashscope Recognition 识别并获取词级时间戳 ...")
        words = transcribe_to_words(wav_path)
        print(f"获得 {len(words)} 个词")

        print("③ 按局部词间间隔切分歌词句 ...")
        lines = split_by_gaps(words)
        print(f"切分为 {len(lines)} 行")

        out_path = str(Path(mp3_path).with_suffix(".lrc"))
        write_lrc(lines, out_path)
    except Exception as e:
        print(f"Error occurred:{e}!!!")
    finally:
        if os.path.exists(wav_path):
            try:
                os.remove(wav_path)
            except OSError:
                pass

# 音频文件一致性检测（缓存）
def file_sha256(path: str, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


if __name__ == "__main__":
    main()


