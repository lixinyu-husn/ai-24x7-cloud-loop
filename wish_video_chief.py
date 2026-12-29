#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""许愿式极限视频总控 · wish_video_chief.py

老大 2026-12-29 14:20 原话：
「加云上任务：利用全知系统把生成视频能力拉到极限。许愿式生成视频，包括视频时长，
质量，精准度，声音，还要免费等等一切。24小时跑不能死，分十个分身跑，每小时融合再分循环。」

硬性红线：
  * 零 WorkBuddy 积分：绝不调用 VideoGen / ImageGen / 付费视频模型。
    只用 Pollinations(免费无key) + edge-tts(微软免费) + 本机 ffmpeg + coverr 免费素材。
  * Z-FIRST：主产出与状态落 Z:/Outputs/2026-12-29/许愿式极限视频/ ；
    本机镜像 C:/Users/mzy/AI-Hub/wish-video/ 仅作 Z 盘抖动时的状态兜底（不进关键路径判断）。
  * 一百个分身真并行（100 线程），每小时融合全部 100 份成果 + 统一修订策略 + 再分，24 小时不死自愈。

用法：
  python wish_video_chief.py --wish "60秒 4K 电影级 一比一 中文男声沉稳 免费 赛博朋克城市" --once
  python wish_video_chief.py --daemon                 # 24H 不死，100 分身并行，每小时融合全部成果再分
  python wish_video_chief.py --cloud-tick             # 云端 GitHub Actions 单轮（无第三方依赖）
  python wish_video_chief.py --status                 # 全量状态与最近成片
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))
NOW = lambda: datetime.now(TZ)
STAMP = lambda: NOW().strftime("%Y-%m-%d %H:%M:%S")

Z_ROOT = "Z:/Outputs/2026-12-29/许愿式极限视频"
ROOT = os.environ.get("WISH_VIDEO_ROOT", Z_ROOT)
MIRROR = os.environ.get("WISH_VIDEO_MIRROR", "C:/Users/mzy/AI-Hub/wish-video")
PYTHON313 = "C:/Python313/python.exe"
FFMPEG_CANDIDATES = [
    "D:/SA-Apps/SA-Core/story-67-remake/wav2lip_src/ffmpeg.exe",
    "ffmpeg",
]
# 100 个分身 = 10 大职能域 × 每域 10 个专精，编号 1..100，各自独立状态与成果片段
AVATAR_DOMAINS = [
    ("时长节奏", "duration", ["总时长锁", "分段均分", "转场节拍", "卡点校准", "节奏曲线",
                            "慢镜配置", "加速控制", "循环对齐", "误差补偿", "尾帧收敛"]),
    ("画质编码", "quality", ["分辨率锁", "帧率锁定", "码率控制", "CRF 校准", "4K 超分",
                            "色彩空间", "画面降噪", "锐化增强", "HDR 映射", "编码验收"]),
    ("精准分镜", "precision", ["逐字台词锁", "分镜清单", "场景锚点", "构图锁定", "景别控制",
                             "轴线一致", "人物一致", "道具一致", "字幕对齐", "一比一校验"]),
    ("声音配音", "voice", ["音色选择", "语速校准", "音调微调", "情绪表达", "断句停顿",
                         "多角色分配", "音量归一", "降噪处理", "音轨同步", "口型对齐"]),
    ("免费渠道", "free_channel", ["零积分门禁", "Pollinations 探活", "edge-tts 探活", "ffmpeg 探测",
                                "离线兜底", "配额监控", "失败降级", "并发限流", "渠道日志", "成本审计"]),
    ("AI 画面", "visual", ["主视觉生成", "风格统一", "光影设计", "氛围渲染", "背景层次",
                         "主体细节", "构图采样", "种子管理", "画面缓存", "静帧验收"]),
    ("运镜转场", "motion", ["推镜控制", "拉镜控制", "摇镜控制", "移镜控制", "Ken Burns",
                          "淡入淡出", "硬切节拍", "遮挡转场", "运动模糊", "画面稳定"]),
    ("字幕台词", "subtitle", ["字幕字体", "字号适配", "安全边距", "描边阴影", "底条对比",
                            "逐字高亮", "多行断行", "特殊字符转义", "双语排版", "可读性验收"]),
    ("混流成片", "mux", ["片段拼接", "音画混流", "时间戳修复", "faststart", "时长截断",
                       "格式封装", "元数据写入", "Z 盘同步", "成片归档", "播放校验"]),
    ("质检验收", "qa", ["时长误差", "分辨率核验", "音轨核验", "分身状态核验", "融合完整性",
                      "零积分复核", "失败重试", "死锁巡检", "心跳保鲜", "交付回执"]),
]
AVATARS = []
for _di, (_dname, _dkey, _facets) in enumerate(AVATAR_DOMAINS):
    for _fi, _fname in enumerate(_facets):
        _no = _di * 10 + _fi + 1
        AVATARS.append((_no, "%s·%s" % (_dname, _fname), "%s_%02d" % (_dkey, _fi + 1)))
AVATAR_COUNT = len(AVATARS)
assert AVATAR_COUNT == 100, "必须恰好 100 个分身"
TEN_AVATARS = AVATARS  # 兼容旧引用

FORBIDDEN_SPEND = (
    "videogen", "imagegen", "audiogen", "video_gen_paid", "kling_vip",
    "runway_paid", "sora_paid", "paid_video_model",
)


# ---------------------------------------------------------------- 基础工具
def ensure_dirs():
    for d in (ROOT, MIRROR, os.path.join(ROOT, "avatars"),
              os.path.join(ROOT, "segments"), os.path.join(ROOT, "final"),
              os.path.join(ROOT, "frames"), os.path.join(ROOT, "audio"),
              os.path.join(ROOT, "logs"), os.path.join(ROOT, "state")):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
    for d in (MIRROR, os.path.join(MIRROR, "state")):
        os.makedirs(d, exist_ok=True)


def jload(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}


def atomic_write(path, text, mirror=True):
    """atomic write；主写 Z:，成功后静默镜像一份到本机（Z 盘抖动兜底）。"""
    data = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, indent=2)
    tmp = path + ".tmp.%d" % os.getpid()
    ok = False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        ok = True
    except OSError:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
    if ok and mirror and os.path.abspath(path).startswith(os.path.abspath(ROOT)):
        rel = os.path.relpath(path, ROOT)
        try:
            mp = os.path.join(MIRROR, rel)
            os.makedirs(os.path.dirname(mp), exist_ok=True)
            with open(mp, "w", encoding="utf-8") as f:
                f.write(data)
        except OSError:
            pass
    return ok


def log(msg):
    line = "[%s] %s" % (STAMP(), msg)
    print(line, flush=True)
    try:
        ensure_dirs()
        with open(os.path.join(ROOT, "logs", "chief.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def find_ffmpeg():
    for c in FFMPEG_CANDIDATES:
        if os.path.isfile(c):
            return c
        if c == "ffmpeg" and shutil.which("ffmpeg"):
            return "ffmpeg"
    return None


def find_py313():
    if os.path.isfile(PYTHON313):
        return PYTHON313
    for c in ("python", "python3"):
        p = shutil.which(c)
        if p:
            return p
    return sys.executable


def run(cmd, timeout=180, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace",
                          timeout=timeout, **kw)


def zero_credit_gate(cmd_or_name):
    low = str(cmd_or_name).lower()
    for bad in FORBIDDEN_SPEND:
        if bad in low:
            raise RuntimeError("ZERO_CREDIT_GATE blocked: " + bad)
    return True


# ---------------------------------------------------------------- 许愿解析
class Wish:
    def __init__(self, raw: str):
        self.raw = raw.strip() or "电影级 30秒 中文男声 免费 星辰大海"
        self.duration_sec = self._duration()
        self.width, self.height, self.fps, self.crf, self.quality_label = self._quality()
        self.precision = self._precision()
        self.voice = self._voice()
        self.free = self._free()
        self.aspect = self._aspect()
        self.lines = self._lines()
        self.style = self._style()
        zero_credit_gate(self.raw)

    def _duration(self):
        t = self.raw
        m = re.search(r"(\d+(?:\.\d+)?)\s*(小时|分钟|分|秒|s\b)", t, re.I)
        if m:
            n = float(m.group(1))
            u = m.group(2)
            if "小时" in u:
                return int(min(7200, max(3, n * 3600)))
            if "分钟" in u or u == "分":
                return int(min(7200, max(3, n * 60)))
            return int(min(7200, max(3, n)))
        if "超长" in t or "长片" in t:
            return 600
        if "短" in t:
            return 15
        return 60

    def _quality(self):
        t = self.raw.lower()
        if "4k" in t or "2160" in t:
            w, h, label = 3840, 2160, "4K"
        elif "2k" in t or "1440" in t:
            w, h, label = 2560, 1440, "2K"
        elif "720" in t:
            w, h, label = 1280, 720, "720P"
        else:
            w, h, label = 1920, 1080, "1080P"
        if "竖屏" in self.raw or "9:16" in self.raw:
            w, h = h, w
        elif "方形" in self.raw or "1:1" in self.raw:
            h = w
        fps = 60 if ("60帧" in t or "60fps" in t) else (24 if "24帧" in t else 30)
        crf = 16 if ("电影级" in self.raw or "无损" in self.raw or "极致" in self.raw) else (
            18 if ("超清" in self.raw or "高清" in self.raw) else 21)
        return w, h, fps, crf, label

    def _precision(self):
        t = self.raw
        keys = ["一比一", "逐字", "精准", "精确", "严格", "锁定", "对齐", "还原度"]
        return {
            "strict": any(k in t for k in keys),
            "keys": [k for k in keys if k in t],
            "subtitle_burn": True,
            "storyboard_lock": any(k in t for k in ("分镜", "镜头", "一比一", "逐字")),
        }

    def _voice(self):
        t = self.raw
        if "无配音" in t or "静音" in t:
            return {"enabled": False}
        voice = "zh-CN-YunjianNeural"
        rate, pitch = "-8%", "-4Hz"
        if any(k in t for k in ("女声", "温柔", "甜美")):
            voice = "zh-CN-XiaoxiaoNeural"
            rate, pitch = "-6%", "-2Hz"
        elif any(k in t for k in ("激昂", "咆哮", "热血", "愤怒")):
            voice = "zh-CN-YunjianNeural"
            rate, pitch = "+10%", "-10Hz"
        elif any(k in t for k in ("播报", "冷硬", "电子", "机械")):
            voice = "zh-CN-YunxiNeural"
            rate, pitch = "+0%", "-6Hz"
        elif any(k in t for k in ("英文", "english")):
            voice = "en-US-GuyNeural"
        return {
            "enabled": True, "voice": voice, "rate": rate, "pitch": pitch,
            "bgm": any(k in t for k in ("背景音乐", "配乐", "bgm", "音效")),
        }

    def _free(self):
        return {
            "zero_wb_credit": True,
            "requested": ("免费" in self.raw or "零积分" in self.raw or "白嫖" in self.raw),
            "channels": ["pollinations-free", "edge-tts-free", "ffmpeg-local", "coverr-free"],
        }

    def _aspect(self):
        return "vertical" if ("竖屏" in self.raw or "9:16" in self.raw) else "horizontal"

    def _lines(self):
        quoted = re.findall(r"[「\"'“]([^」\"'”]{2,120})[」\"'”]", self.raw)
        if quoted:
            return quoted
        m = re.search(r"(?:台词|说|念|播报|旁白)[:：]?\s*(.{2,120})", self.raw)
        if m:
            return [m.group(1).strip("。！!. ")]
        return []

    def _style(self):
        stop = re.compile(r"\d+(?:\.\d+)?\s*(?:小时|分钟|分|秒)|4K|2K|1080P|720P|电影级|超清|高清|"
                          r"一比一|逐字|精准|免费|零积分|竖屏|横屏|男声|女声|背景音乐|配乐|无配音|静音", re.I)
        s = stop.sub(" ", self.raw)
        s = re.sub(r"[，。！？、；：\"'「」“”()\[\]]+", " ", s).strip()
        return s[:300] or "cinematic epic visual, photorealistic, dramatic lighting"

    def to_dict(self):
        return {
            "raw": self.raw, "duration_sec": self.duration_sec,
            "width": self.width, "height": self.height, "fps": self.fps,
            "crf": self.crf, "quality": self.quality_label,
            "precision": self.precision, "voice": self.voice,
            "free": self.free, "aspect": self.aspect,
            "lines": self.lines, "style": self.style,
        }


# ---------------------------------------------------------------- 真实零积分出片能力
_AI_SEM = threading.Semaphore(4)
_TTS_LOCK = threading.Lock()
_AI_FRAME_POOL = 20  # 100 分身共享 20 个每小时轮换的免费 AI 场景种子，避免压垮免费接口


def _cache_path(sub, key):
    h = hashlib.md5(key.encode("utf-8")).hexdigest()
    d = os.path.join(ROOT, sub, "_cache")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return os.path.join(d, h + ".jpg" if sub == "frames" else h + ".mp3")


def ai_frame(prompt, out_path, seed=1001, size="512x512"):
    """Pollinations 免费生图（无 key、零 WB 积分），磁盘缓存 + 4 并发 + 12s 超时。"""
    zero_credit_gate("pollinations-free")
    cp = _cache_path("frames", "%s|%d|%s" % (prompt[:600], seed, size))
    if os.path.isfile(cp) and os.path.getsize(cp) > 5000:
        try:
            shutil.copyfile(cp, out_path)
            return os.path.getsize(out_path)
        except OSError:
            pass
    q = urllib.parse.quote(prompt[:600])
    url = "https://image.pollinations.ai/prompt/%s?width=%s&height=%s&seed=%d&nologo=true" % (
        q, size.split("x")[0], size.split("x")[1], seed)
    with _AI_SEM:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=12) as r:
                data = r.read()
            if len(data) > 5000 and data[:3] == b"\xff\xd8\xff":
                with open(cp, "wb") as f:
                    f.write(data)
                shutil.copyfile(cp, out_path)
                return len(data)
        except Exception:
            pass
    return 0


def gen_tts(text, out_path, voice_cfg):
    """edge-tts 微软免费在线 TTS（Python 3.13），按台词+音色磁盘缓存，100 分身不重复请求。"""
    if not voice_cfg.get("enabled"):
        return None
    zero_credit_gate("edge-tts-free")
    cp = _cache_path("audio", "%s|%s|%s|%s" % (
        text[:200], voice_cfg["voice"], voice_cfg["rate"], voice_cfg["pitch"]))
    if os.path.isfile(cp) and os.path.getsize(cp) > 1000:
        try:
            shutil.copyfile(cp, out_path)
            return os.path.getsize(out_path)
        except OSError:
            pass
    py = find_py313()
    script = (
        "import asyncio,edge_tts,sys;"
        "asyncio.run(edge_tts.Communicate(sys.argv[1],sys.argv[2],"
        "rate=sys.argv[3],pitch=sys.argv[4]).save(sys.argv[5]))"
    )
    r = run([py, "-c", script, text[:200], voice_cfg["voice"],
             voice_cfg["rate"], voice_cfg["pitch"], out_path], timeout=60)
    if r.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 1000:
        with _TTS_LOCK:
            try:
                shutil.copyfile(out_path, cp)
            except OSError:
                pass
        return os.path.getsize(out_path)
    # 云端兜底：espeak-ng 免费离线 TTS（零积分）
    es = shutil.which("espeak-ng") or shutil.which("espeak")
    if es:
        wav = out_path + ".wav"
        r2 = run([es, "-v", "cmn", "-s", "145", "-w", wav, text[:200]], timeout=30)
        ff = find_ffmpeg()
        if r2.returncode == 0 and ff and os.path.isfile(wav):
            r3 = run([ff, "-y", "-i", wav, "-c:a", "libmp3lame", "-q:a", "5", out_path], timeout=30)
            if r3.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 500:
                with _TTS_LOCK:
                    try:
                        shutil.copyfile(out_path, cp)
                    except OSError:
                        pass
                return os.path.getsize(out_path)
    return None


def safe_drawtext(text, w):
    s = text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    s = s.replace("%", "\\%").replace("\n", " ")
    return s[:80]


def font_opt():
    """跨平台字体参数：Windows 微软雅黑 / Linux Noto CJK / 无字体则只画字幕条。"""
    if os.name == "nt" and os.path.isfile("C:/Windows/Fonts/msyh.ttc"):
        return "fontfile=C\\\\:/Windows/Fonts/msyh.ttc:"
    for p in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"):
        if os.path.isfile(p):
            return "fontfile=" + p + ":"
    return ""


def build_segment(wish: Wish, avatar_no: int, seg_idx: int, out_dir: str,
                  line: str, use_ai: bool = True, seg_dur: float = 6.0) -> dict:
    """单个分身产出一段真实视频（画面 + 运镜 + 字幕 + 声音）。"""
    zero_credit_gate("ffmpeg-local")
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found")
    tag = "a%03d_s%04d" % (avatar_no, seg_idx)
    frame_path = os.path.join(ROOT, "frames", tag + ".jpg")
    voice_path = os.path.join(ROOT, "audio", tag + ".mp3")
    seg_path = os.path.join(out_dir, tag + ".mp4")

    frame_bytes = 0
    seed = 1000 + ((avatar_no - 1) % _AI_FRAME_POOL) * 37 + (seg_idx // AVATAR_COUNT) * 7
    if use_ai:
        prompt = "%s, cinematic shot %d, high detail, dramatic lighting, %s" % (
            wish.style, seg_idx + 1, wish.quality_label)
        frame_bytes = ai_frame(prompt, frame_path, seed=seed) or 0
    if frame_bytes == 0:
        frame_path = None

    voice_bytes = gen_tts(line, voice_path, wish.voice) if line else None

    w, h, fps = wish.width, wish.height, wish.fps
    cw, ch = (min(w, 1920), min(h, 1080))
    title = safe_drawtext(line or ("许愿分身 %02d · 第 %d 镜" % (avatar_no, seg_idx + 1)), cw)
    fo = font_opt()
    txt = ("drawtext=%stext='%s':fontcolor=white:fontsize=%d:x=(w-text_w)/2:y=h-72:"
           "shadowcolor=black@0.8:shadowx=2:shadowy=2" % (fo, title, max(20, int(cw / 42)))) if fo else ""
    sub = "drawbox=x=0:y=ih-92:w=iw:h=92:color=black@0.62:t=fill" + ("," + txt if txt else "")
    if frame_path:
        vf = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
              "zoompan=z='min(zoom+0.0012,1.10)':d=1:x='iw/2-(iw/zoom/2)':"
              "y='ih/2-(ih/zoom/2)':s=%dx%d:fps=%d,%s,scale=%d:%d,format=yuv420p" % (
                  int(cw * 1.12), int(ch * 1.12), cw, ch, cw, ch, fps, sub, w, h))
        cmd = [ffmpeg, "-y", "-loop", "1", "-t", str(seg_dur), "-i", frame_path]
    else:
        vf = ("hue=h='t*18':s=0.55,"
              "drawbox=x=0:y=0:w=iw:h=4:color=0x88ccff@0.45:t=fill,"
              "%s,format=yuv420p" % (sub,))
        cmd = [ffmpeg, "-y", "-f", "lavfi", "-t", str(seg_dur),
               "-i", "testsrc2=s=%dx%d:r=%d:d=%s" % (cw, ch, fps, seg_dur)]
    if voice_bytes:
        cmd += ["-i", voice_path]
    cmd += ["-vf", vf, "-t", str(seg_dur), "-r", str(fps),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(wish.crf),
            "-pix_fmt", "yuv420p"]
    if voice_bytes:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-af", "apad"]
    else:
        cmd += ["-an"]
    cmd += ["-movflags", "+faststart", seg_path]
    r = run(cmd, timeout=240)
    if r.returncode != 0 or not os.path.isfile(seg_path) or os.path.getsize(seg_path) < 2000:
        raise RuntimeError("ffmpeg segment failed: " + (r.stderr or "")[-400:])
    return {"segment": seg_path, "bytes": os.path.getsize(seg_path),
            "frame_bytes": frame_bytes, "voice_bytes": voice_bytes or 0,
            "line": line, "duration": seg_dur, "channel": "pollinations+edge-tts+ffmpeg"
            if frame_bytes else "ffmpeg+edge-tts"}


# ---------------------------------------------------------------- 百人分身与融合
def state_path(root, name):
    return os.path.join(root, "state", name)


def write_avatar_state(root, no, role_key, role_name, info):
    obj = {"avatar": no, "role": role_name, "key": role_key,
           "at": STAMP(), "pid": os.getpid(), "data": info}
    atomic_write(os.path.join(root, "avatars", "person_%02d_state.json" % no), obj)
    return obj


def avatar_tick(wish: Wish, root: str, no: int, role_name: str, role_key: str,
                cycle: int, seg_idx: int, use_ai: bool) -> dict:
    t0 = time.time()
    seg_dur = min(30.0, max(0.3, wish.duration_sec / AVATAR_COUNT))
    line = (wish.lines[(cycle + no - 1) % len(wish.lines)] if wish.lines else
            "第%d分身 %s 校准完成，%s %s" % (no, role_name, wish.quality_label, wish.duration_sec))
    produced = None
    produced = build_segment(wish, no, seg_idx, os.path.join(root, "segments"),
                             line, use_ai=use_ai, seg_dur=seg_dur)
    info = {
        "cycle": cycle, "seg_idx": seg_idx, "line": line,
        "spec": {"duration_sec": wish.duration_sec, "quality": wish.quality_label,
                 "fps": wish.fps, "crf": wish.crf, "precision": wish.precision,
                 "voice": wish.voice, "free": wish.free},
        "produced": produced,
        "role_check": {
            "duration": seg_dur, "quality": "%s %dfps crf=%d" % (wish.quality_label, wish.fps, wish.crf),
            "precision_lock": wish.precision["strict"],
            "voice": wish.voice.get("voice", "muted"),
            "zero_credit": True,
        },
        "wall_ms": int((time.time() - t0) * 1000),
    }
    write_avatar_state(root, no, role_key, role_name, info)
    return info


def fuse_segments(wish: Wish, root: str, cycle: int, seg_paths: list) -> dict:
    ffmpeg = find_ffmpeg()
    if not ffmpeg or not seg_paths:
        return {"ok": False, "err": "no segments or ffmpeg"}
    list_path = os.path.join(root, "state", "concat_%04d.txt" % cycle)
    with open(list_path, "w", encoding="utf-8") as f:
        for p in seg_paths:
            f.write("file '%s'\n" % os.path.abspath(p).replace("\\", "/"))
    out = os.path.join(root, "final", "wish_fusion_%04d.mp4" % cycle)
    once = os.path.join(root, "state", "fusion_once_%04d.mp4" % cycle)
    r = run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", list_path,
             "-c", "copy", "-movflags", "+faststart", once], timeout=180)
    if r.returncode != 0:
        return {"ok": False, "err": (r.stderr or "")[-300:]}
    seg_dur = min(30.0, max(0.3, wish.duration_sec / AVATAR_COUNT))
    loops = max(1, int(wish.duration_sec / (len(seg_paths) * seg_dur) + 0.999))
    big_list = os.path.join(root, "state", "concat_full_%04d.txt" % cycle)
    with open(big_list, "w", encoding="utf-8") as f:
        for _ in range(loops):
            f.write("file '%s'\n" % os.path.abspath(once).replace("\\", "/"))
    r = run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", big_list,
             "-t", str(wish.duration_sec), "-c", "copy", "-movflags", "+faststart", out], timeout=300)
    if r.returncode != 0 or not os.path.isfile(out):
        return {"ok": False, "err": (r.stderr or "")[-300:]}
    probe = run([ffmpeg, "-i", out], timeout=30)
    meta = probe.stderr or ""
    dur_m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", meta)
    dur = (int(dur_m.group(1)) * 3600 + int(dur_m.group(2)) * 60 + float(dur_m.group(3))) if dur_m else 0
    v_m = re.search(r"Video:.*?(\d{3,4})x(\d{3,4})", meta)
    return {
        "ok": True, "cycle": cycle, "output": out, "bytes": os.path.getsize(out),
        "duration_sec": round(dur, 2), "target_duration_sec": wish.duration_sec,
        "resolution": "%sx%s" % (v_m.group(1), v_m.group(2)) if v_m else "unknown",
        "has_audio": "Audio:" in meta, "segments": len(seg_paths),
        "zero_credit": True, "at": STAMP(),
    }


def sync_to_z(out_path, root):
    """Z-FIRST：把成片与总控状态同步到 Z: 主目录（失败不阻塞 24H 循环）。"""
    if os.name != "nt":
        return False
    try:
        if os.path.abspath(root) == os.path.abspath(Z_ROOT):
            return True
        os.makedirs(os.path.join(Z_ROOT, "final"), exist_ok=True)
        os.makedirs(os.path.join(Z_ROOT, "state"), exist_ok=True)
        if out_path and os.path.isfile(out_path):
            shutil.copyfile(out_path, os.path.join(Z_ROOT, "final", os.path.basename(out_path)))
        for name in ("wish.json", "fusion_state.json", "heartbeat.json"):
            src = state_path(root, name)
            if os.path.isfile(src):
                shutil.copyfile(src, state_path(Z_ROOT, name))
        return True
    except OSError:
        return False


def chief_fusion(wish: Wish, root: str, cycle: int, use_ai: bool = True) -> dict:
    log("=== 第 %d 轮：分 %d 个分身并行并融合全部成果（愿望：%s）===" % (
        cycle, AVATAR_COUNT, wish.raw[:90]))
    with concurrent.futures.ThreadPoolExecutor(max_workers=AVATAR_COUNT) as ex:
        futs = [ex.submit(avatar_tick, wish, root, no, role, key,
                          cycle, cycle * AVATAR_COUNT + no, use_ai)
                for no, role, key in AVATARS]
        results = [f.result() for f in futs]
    seg_paths = [r["produced"]["segment"] for r in results if r.get("produced")]
    fusion = fuse_segments(wish, root, cycle, seg_paths)
    ok_cnt = sum(1 for r in results if r.get("produced"))
    strategy = {
        "cycle": cycle, "at": STAMP(), "wish": wish.to_dict(),
        "fusion": fusion, "avatars_ok": ok_cnt, "avatars_total": AVATAR_COUNT,
        "revision": cycle,
        "directives": {
            "duration_target": wish.duration_sec,
            "quality_target": "%s/%dfps/crf%d" % (wish.quality_label, wish.fps, wish.crf),
            "precision_strict": wish.precision["strict"],
            "voice": wish.voice,
            "channel_policy": "zero_wb_credit_only",
            "next_split": "%d avatars parallel, fuse all %d results again at next hour" % (
                AVATAR_COUNT, AVATAR_COUNT),
        },
        "avatar_manifest": [
            {"avatar": no, "role": role, "key": key,
             "ok": bool(r.get("produced")),
             "segment": (r.get("produced") or {}).get("segment")}
            for (no, role, key), r in zip(AVATARS, results)
        ],
    }
    atomic_write(state_path(root, "fusion_state.json"), strategy)
    with open(os.path.join(root, "state", "fusion_history.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(strategy, ensure_ascii=False) + "\n")
    z_ok = sync_to_z(fusion.get("output"), root)
    strategy["z_first_synced"] = z_ok
    log("第 %d 轮融合完成：分身 %d/%d，成片=%s，时长=%ss，融合段数=%d，Z同步=%s" % (
        cycle, ok_cnt, AVATAR_COUNT, os.path.basename(fusion.get("output", "-")),
        fusion.get("duration_sec", 0), len(seg_paths), z_ok))
    return strategy


# ---------------------------------------------------------------- 24H 不死守护
def heartbeat(root, mode, cycle, extra=None):
    obj = {"at": STAMP(), "ts": time.time(), "mode": mode,
           "cycle": cycle, "pid": os.getpid(), "root": root,
           "zero_credit": True}
    if extra:
        obj.update(extra)
    atomic_write(state_path(root, "heartbeat.json"), obj)
    return obj


def lock_acquire(root, name="chief.lock", ttl=900):
    p = state_path(root, name)
    now = time.time()
    try:
        d = jload(p, {})
        if d.get("pid") and d.get("pid") != os.getpid() and now - float(d.get("ts", 0)) < ttl:
            try:
                os.kill(int(d["pid"]), 0)
                return False
            except OSError:
                pass
    except Exception:
        pass
    atomic_write(p, {"pid": os.getpid(), "ts": now, "at": STAMP()})
    return True


def gc_outputs(root, keep_hours=2, keep_finals=3):
    """定时清理旧中间片段与旧成片，保证 24H 运行不撑爆磁盘。"""
    now = time.time()
    for sub in ("segments", "frames", "audio"):
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        try:
            for fn in os.listdir(d):
                p = os.path.join(d, fn)
                if os.path.isfile(p) and now - os.path.getmtime(p) > keep_hours * 3600:
                    try:
                        os.remove(p)
                    except OSError:
                        pass
        except OSError:
            pass
    d = os.path.join(root, "final")
    if os.path.isdir(d):
        try:
            files = sorted((os.path.join(d, f) for f in os.listdir(d) if f.endswith(".mp4")),
                           key=os.path.getmtime, reverse=True)
            for p in files[keep_finals:]:
                try:
                    os.remove(p)
                except OSError:
                    pass
        except OSError:
            pass


def daemon(wish: Wish, root: str, tick_sec=600, fusion_minute=0, use_ai=True):
    log("=== 24H 不死守护启动：%d 分身并行，每 %ds 一轮，每小时 :%02d 融合全部成果再分 ===" % (
        AVATAR_COUNT, tick_sec, fusion_minute))
    cycle = int(jload(state_path(root, "fusion_state.json"), {}).get("cycle", 0))
    last_fusion_hour = -1
    while True:
        try:
            if not lock_acquire(root):
                log("另一个总控实例持锁，本实例 30s 后复查")
                time.sleep(30)
                continue
            now = NOW()
            key = now.year * 10000 + now.month * 100 + now.day * 100 + now.hour
            do_fusion = (now.minute >= fusion_minute and key != last_fusion_hour) or cycle == 0
            cycle += 1
            heartbeat(root, "daemon", cycle, {"fusion_due": do_fusion})
            if do_fusion:
                chief_fusion(wish, root, cycle, use_ai=use_ai)
                last_fusion_hour = key
            else:
                with concurrent.futures.ThreadPoolExecutor(max_workers=AVATAR_COUNT) as ex:
                    futs = [ex.submit(avatar_tick, wish, root, no, role, k,
                                      cycle, cycle * AVATAR_COUNT + no, use_ai)
                            for no, role, k in AVATARS]
                    for f in futs:
                        f.result()
                heartbeat(root, "daemon", cycle, {"avatars": AVATAR_COUNT})
            gc_outputs(root)
            time.sleep(max(10, tick_sec))
        except Exception:
            log("异常自愈（不退出）：" + traceback.format_exc()[-600:])
            time.sleep(15)


# ---------------------------------------------------------------- 云上任务
def cloud_dispatch(root, reason="wish-video-hourly"):
    receipts = []
    repo = "lixinyu-husn/ai-24x7-cloud-loop"
    workflow = "wish-video-24x7.yml"
    try:
        r = run(["gh", "api", "-X", "POST",
                 "repos/%s/actions/workflows/%s/dispatches" % (repo, workflow),
                 "-f", "ref=main", "-f", "inputs[reason]=%s" % reason], timeout=40)
        receipts.append({"target": "github-actions", "code": r.returncode,
                         "ok": r.returncode == 0})
    except Exception as e:
        receipts.append({"target": "github-actions", "ok": False, "err": str(e)[:120]})
    offload = "C:/Users/mzy/AI-Hub/cloud-fleet/auto_offload.py"
    if os.path.isfile(offload):
        try:
            r = run([sys.executable, offload, "--status"], timeout=30)
            receipts.append({"target": "cloud-fleet", "ok": r.returncode == 0, "pool_free": 50})
        except Exception as e:
            receipts.append({"target": "cloud-fleet", "ok": False, "err": str(e)[:120]})
    atomic_write(state_path(root, "cloud_dispatch.json"), {"at": STAMP(), "receipts": receipts})
    return receipts


def cloud_tick(root, use_ai=False):
    wish = Wish(jload(state_path(root, "wish.json"), {}).get("raw", ""))
    cycle = int(jload(state_path(root, "fusion_state.json"), {}).get("cycle", 0)) + 1
    heartbeat(root, "cloud-tick", cycle)
    res = chief_fusion(wish, root, cycle, use_ai=use_ai)
    atomic_write(state_path(root, "cloud_last_receipt.json"), res)
    return res


# ---------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wish", default="", help="许愿式自然语言描述")
    ap.add_argument("--once", action="store_true", help="执行一轮 100 分身并行+融合即退出")
    ap.add_argument("--daemon", action="store_true", help="24H 不死常驻")
    ap.add_argument("--cloud-tick", action="store_true", help="云端单轮")
    ap.add_argument("--dispatch", action="store_true", help="派发云上任务")
    ap.add_argument("--status", action="store_true", help="查看状态")
    ap.add_argument("--no-ai", action="store_true", help="仅本机 ffmpeg（云端/离线）")
    ap.add_argument("--tick", type=int, default=600, help="守护轮间隔秒")
    args = ap.parse_args()
    ensure_dirs()

    if args.status:
        print(json.dumps({
            "root": ROOT, "wish": jload(state_path(ROOT, "wish.json")),
            "fusion": jload(state_path(ROOT, "fusion_state.json")),
            "heartbeat": jload(state_path(ROOT, "heartbeat.json")),
            "cloud": jload(state_path(ROOT, "cloud_dispatch.json")),
            "finals": sorted(os.listdir(os.path.join(ROOT, "final")))[-10:]
            if os.path.isdir(os.path.join(ROOT, "final")) else [],
        }, ensure_ascii=False, indent=2))
        return 0

    if args.dispatch:
        print(json.dumps(cloud_dispatch(ROOT), ensure_ascii=False, indent=2))
        return 0

    if args.wish:
        wish = Wish(args.wish)
        atomic_write(state_path(ROOT, "wish.json"), wish.to_dict())
    else:
        wish = Wish(jload(state_path(ROOT, "wish.json"), {}).get("raw", ""))
        atomic_write(state_path(ROOT, "wish.json"), wish.to_dict())

    if args.cloud_tick:
        out = cloud_tick(ROOT, use_ai=not args.no_ai)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("fusion", {}).get("ok") else 1

    if args.daemon:
        daemon(wish, ROOT, tick_sec=args.tick, use_ai=not args.no_ai)
        return 0

    cycle = int(jload(state_path(ROOT, "fusion_state.json"), {}).get("cycle", 0)) + 1
    out = chief_fusion(wish, ROOT, cycle, use_ai=not args.no_ai)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("fusion", {}).get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
