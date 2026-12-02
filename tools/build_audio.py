"""Generate static Korean speech for the public study site (no user inputs)."""
from pathlib import Path
from html.parser import HTMLParser
import json, re, shutil, subprocess, hashlib, tempfile
from supertonic import TTS
import numpy as np

class Words(HTMLParser):
    def __init__(self):
        super().__init__()
        self.words = set()
    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == "data-say" and v and re.search("[가-힣]", v) and not re.search("[○{}$<>]", v):
                self.words.add(v.strip())

root = Path(__file__).resolve().parents[1]
site = root / "_site"
site.mkdir(exist_ok=True)
for name in ("index.html", "manifest.webmanifest", "sw.js", "icon.svg", ".nojekyll", "robots.txt"):
    shutil.copy2(root / name, site / name)
source = (root / "index.html").read_text(encoding="utf-8")
parser = Words()
parser.feed(source)
words = parser.words
words.update(chr(44032 + (c*21+v)*28) for c in range(19) for v in range(21))
words.update(chr(44032+(11*21+v)*28+t) for v in [0,20,13,18,5,1,8,4] for t in [16,4,21,8,1,7,17])
words.update(["안녕하세요", "안녕하세요.", "반갑습니다.", "저는 학생입니다.", "감사합니다", "고맙습니다", "안녕히 가세요.", "아이", "오이", "우유", "예", "네", "아뇨", "나", "아버지", "어머니", "누나", "언니", "버스", "선생님", "공부", "바지", "남자"])
words = sorted(w for w in words if 0 < len(w) <= 120)
cache = root / ".audio-cache"
cache.mkdir(exist_ok=True)
audio_dir = site / "audio"
audio_dir.mkdir(exist_ok=True)
tts = TTS(auto_download=True)
style = tts.get_voice_style(voice_name="F1")
mapping = {}
failed = []
with tempfile.TemporaryDirectory() as tmp:
    wav_file = Path(tmp)/"speech.wav"
    for i, word in enumerate(words, 1):
        key = hashlib.sha256(("supertonic3-f1-ko-v1:" + word).encode()).hexdigest()[:24] + ".mp3"
        dest = cache/key
        try:
            if not dest.exists() or dest.stat().st_size < 512:
                wav, _ = tts.synthesize(word, voice_style=style, lang="ko", total_steps=8, speed=1.0)
                values = np.asarray(wav)
                if not values.size or not np.isfinite(values).all() or np.max(np.abs(values)) < 0.0001:
                    raise ValueError("empty or invalid waveform")
                tts.save_audio(wav, str(wav_file))
                subprocess.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-i",str(wav_file),"-ac","1","-ar","24000","-codec:a","libmp3lame","-b:a","48k",str(dest)], check=True)
            if dest.stat().st_size < 512:
                raise ValueError("empty MP3")
            shutil.copy2(dest, audio_dir/key)
            mapping[word] = "./audio/"+key
        except Exception as exc:
            failed.append(word)
            print("Failed:", word, str(exc)[:200], flush=True)
            if dest.exists():
                dest.unlink()
        if i % 25 == 0:
            print(f"Audio: {i}/{len(words)}; {len(failed)} failures", flush=True)
if "안녕하세요" not in mapping or len(mapping) < 0.95*len(words):
    raise RuntimeError(f"Speech build incomplete: {len(mapping)}/{len(words)}")
(site/"audio-map.js").write_text("window.KR_AUDIO="+json.dumps(mapping, ensure_ascii=False)+";\n", encoding="utf-8")
patch = """
const storedSpeech = say;
const mp3Player = document.getElementById('native-audio');
say = function(txt, keep=false, done=null) {
  txt = String(txt).trim();
  const url = window.KR_AUDIO && window.KR_AUDIO[txt];
  if (!url) {
    if ($('audio-mode').value === 'file') {
      lastText = txt;
      fail('这个自由组合或句子暂未生成音频。请选择系统韩语语音，或在翻译中试听。');
      return;
    }
    return storedSpeech(txt,keep,done);
  }
  if ($('audio-mode').value !== 'file') return storedSpeech(txt,keep,done);
  lastText=txt; $('voice-error').hidden=true;
  clearTimeout(watchdog);
  if (!keep) seq++;
  const key=seq;
  stopAudio();
  if (speech && speech.speaking) speech.cancel();
  activeAudio=mp3Player;
  mp3Player.src=url;
  mp3Player.playbackRate=Number($('rate').value);
  mp3Player.onplaying=()=>{if(key===seq)$('voice-status').textContent='MP3 音频播放中：'+txt};
  mp3Player.onended=()=>{if(key===seq){$('voice-status').textContent='音频播放完成：'+txt;if(done)done()}};
  mp3Player.onerror=()=>{if(key===seq)fail('音频文件加载失败，请确认网络或使用系统语音。')};
  try {let p=mp3Player.play();if(p)p.catch(()=>{if(key===seq)fail('浏览器未允许自动播放，请按上方原生播放器的播放键。')})}
  catch(e){fail('无法播放：'+e.message)}
};
$('voice-status').textContent='已加载 '+Object.keys(window.KR_AUDIO||{}).length+' 个预生成韩语音频。';
"""
source=source.replace('<script>const $=','<script src="./audio-map.js"></script><script>const $=',1)
source=source.replace('<option value="system">系统韩语语音（默认）</option>','<option value="file" selected>网站 MP3 音频（默认）</option><option value="system">系统韩语语音</option>',1)
source=source.replace("document.addEventListener('click',e=>{let b=e.target.closest('[data-say]')",patch+"\ndocument.addEventListener('click',e=>{let b=e.target.closest('[data-say]')",1)
source=source.replace('<div id="voice-status" role="status">','<p class="muted">语音文件版 1.2 · '+str(len(mapping))+' 个预生成韩语音频（AI 合成，Supertonic 3 / Supertone，模型 OpenRAIL-M）。普通 MP3 播放不需要系统韩语声音。自由输入的未收录文字仍需其他朗读方式。</p><audio id="native-audio" controls preload="none" src="'+mapping["안녕하세요"]+'" style="width:100%;max-width:500px"></audio><div id="voice-status" role="status">',1)
source=source.replace(":'已选择设备系统语音。'",":$('audio-mode').value==='file'?'已选择网站 MP3 音频。':'已选择设备系统语音。'")
source=source.replace('语音修复版 1.1 · 默认使用设备本地系统接口。','语音文件版 1.2 · 默认使用预生成音频。')
source=source.replace('音频通过浏览器的韩语语音合成播放。','音频可通过网站 MP3 或浏览器的韩语语音合成播放。')
if "const storedSpeech = say;" not in source or 'id="native-audio"' not in source or './audio-map.js' not in source:
    raise RuntimeError("Site integration failed")
(site/"index.html").write_text(source,encoding="utf-8")
sw=(site/"sw.js").read_text(encoding="utf-8").replace("korean-study-v1.1-20261202","korean-study-v1.2-audio").replace("'./icon.svg'","'./icon.svg','./audio-map.js'")
(site/"sw.js").write_text(sw,encoding="utf-8")
(site/"audio-credit.txt").write_text("Synthetic Korean speech: Supertonic 3 by Supertone Inc. Model: https://huggingface.co/Supertone/supertonic-3 ; model license: OpenRAIL-M. These recordings are generated examples, not human recordings. Some isolated or unusual syllables may require pronunciation verification.\n",encoding="utf-8")
print(f"Generated {len(mapping)} of {len(words)} speech clips.", flush=True)
