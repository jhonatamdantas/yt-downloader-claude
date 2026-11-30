"""App logic (no UI): size estimates, info extraction and download via yt-dlp."""
import os
import shutil
import sys

from yt_dlp import YoutubeDL

# bin/ guarda FFmpeg e Deno. No .exe fica em _MEIPASS; rodando o código, ao lado deste arquivo
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
BIN_DIR = os.path.join(BASE_DIR, "bin")
# bin/ entra no PATH: é assim que o yt-dlp encontra o Deno (runtime JS exigido pelo YouTube)
os.environ["PATH"] = BIN_DIR + os.pathsep + os.environ.get("PATH", "")

# (kbps usado na estimativa, argumentos extras do FFmpeg). Ajuste aqui se quiser.
AUDIO_PROFILES = {
    "MP3": {"best": (192, []), "simple": (96, [])},
    "M4A": {"best": (192, []), "simple": (96, [])},
    # WAV: fixamos taxa e canais para o tamanho estimado bater com o arquivo final
    "WAV": {"best": (1411, ["-ar", "44100", "-ac", "2"]),
            "simple": (353, ["-ar", "22050", "-ac", "1"])},
}
AUDIO_LABELS = {"best": "Melhor qualidade", "simple": "Qualidade simples"}
CODEC_NAMES = {"avc1": "H.264", "vp09": "VP9", "vp9": "VP9", "av01": "AV1"}


class Cancelled(Exception):
    """Lançada quando o usuário cancela o download."""


# ---------- Formatação ----------
def _num(value, digits=1):
    return f"{value:.{digits}f}".replace(".", ",")  # vírgula decimal (pt-BR)


def fmt_size(num_bytes):
    """Converte bytes em texto legível (ex.: ~37,2 MB)."""
    if not num_bytes:
        return "tamanho indisponível"
    mb = num_bytes / (1024 * 1024)
    return f"~{_num(mb / 1024, 2)} GB" if mb >= 1024 else f"~{_num(mb)} MB"


def fmt_duration(seconds):
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def describe_audio(fmt, quality):
    if fmt == "WAV":
        return "sem compressão, 44,1 kHz" if quality == "best" else "mono, 22 kHz"
    return f"{AUDIO_PROFILES[fmt][quality][0]} kbps"


def friendly_error(exc, prefix):
    """Mensagem curta para a tela. Nunca levanta erro (antes, texto vazio quebrava o app)."""
    if isinstance(exc, ValueError):  # erros nossos já vêm legíveis
        return str(exc)
    lines = [ln.strip() for ln in str(exc).replace("ERROR: ", "").splitlines() if ln.strip()]
    detail = lines[-1][:150] if lines else type(exc).__name__
    return f"{prefix} {detail}"


def missing_tools():
    """Ferramentas que faltam no PATH (só acontece rodando o código sem fetch_binaries.py)."""
    return [name for name in ("ffmpeg", "ffprobe", "deno") if shutil.which(name) is None]


# ---------- Estimativas ----------
def stream_size(stream, duration):
    """Tamanho do stream: valor informado pelo YouTube ou bitrate x duração."""
    size = stream.get("filesize") or stream.get("filesize_approx")
    if size:
        return size
    tbr = stream.get("tbr")
    return int(tbr * 1000 / 8 * duration) if tbr and duration else 0


def pick_audio(formats, prefer_m4a):
    """Melhor stream só de áudio. Para juntar em MP4 preferimos m4a."""
    audios = [f for f in formats
              if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
    if not audios:
        return None
    return max(audios, key=lambda f: ((f.get("ext") == "m4a") if prefer_m4a else 0,
                                      f.get("abr") or 0))


def build_video_options(info):
    """Uma opção por resolução: melhor vídeo (preferindo MP4) + melhor áudio, com tamanho somado."""
    duration = info.get("duration") or 0
    formats = info.get("formats") or []
    audio = pick_audio(formats, prefer_m4a=True)
    if not audio:
        return []
    audio_size = stream_size(audio, duration)

    best = {}
    for f in formats:
        height = f.get("height")
        only_video = f.get("vcodec") not in (None, "none") and f.get("acodec") in (None, "none")
        if not only_video or not height:
            continue
        key = (height, (f.get("fps") or 30) > 30)  # 30 fps e 60 fps viram opções separadas
        score = (f.get("ext") == "mp4", f.get("tbr") or 0)
        if key not in best or score > best[key][0]:
            best[key] = (score, f)

    options = []
    for key in sorted(best, reverse=True):
        f = best[key][1]
        fps = f.get("fps") or 30
        # Corrige o rótulo de vídeos verticais (Shorts): usa o lado menor, não a altura
        short_side = min(f.get("width") or key[0], key[0])
        codec = CODEC_NAMES.get((f.get("vcodec") or "").split(".")[0], "")
        options.append({
            "label": f"{short_side}p{int(fps) if fps > 30 else ''}",
            "height": short_side,
            "codec": codec,
            "compatible": codec == "H.264",
            "format": f"{f['format_id']}+{audio['format_id']}",
            "size": stream_size(f, duration) + audio_size,
        })
    return options


def default_video_index(options):
    """Pré-seleciona a maior resolução até 1080p (bom equilíbrio entre qualidade e tamanho)."""
    for i, opt in enumerate(options):
        if opt["height"] <= 1080:
            return i
    return 0


def audio_estimate(fmt, quality, duration):
    return int(AUDIO_PROFILES[fmt][quality][0] * 1000 / 8 * (duration or 0))


# ---------- yt-dlp ----------
def fetch_info(url):
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "no_color": True}
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("_type") == "playlist":
        raise ValueError("Esse link é de uma playlist. Cole o link de um vídeo.")
    if info.get("is_live"):
        raise ValueError("Transmissões ao vivo não são suportadas.")
    return info


def download(info, folder, mode, choice, on_progress, on_processing, cancel_event):
    """mode = 'video' ou 'audio'. choice = opção de vídeo (dict) ou (formato, qualidade).
    Retorna o caminho do arquivo final. Levanta Cancelled se o usuário cancelar."""
    duration = info.get("duration") or 0
    done = {"bytes": 0}  # bytes de streams já concluídos (vídeo e áudio baixam em sequência)

    if mode == "video":
        expected = choice["size"]
    else:  # no áudio, o que se baixa é o stream original; a conversão vem depois
        source = pick_audio(info.get("formats") or [], prefer_m4a=False)
        expected = (stream_size(source, duration) if source else 0) or audio_estimate(*choice, duration)

    def progress_hook(d):
        if cancel_event.is_set():
            raise Cancelled()  # interrompe o yt-dlp no meio do download
        if d["status"] == "downloading":
            current = d.get("downloaded_bytes") or 0
            stream_total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            so_far = done["bytes"] + current
            total = max(expected, done["bytes"] + max(current, stream_total), 1)
            parts = [f"{_num(so_far / 1048576)} de {_num(total / 1048576)} MB"]
            if d.get("speed"):
                parts.append(f"{_num(d['speed'] / 1048576)} MB/s")
            if d.get("eta"):
                parts.append(f"faltam {fmt_duration(d['eta'])}")
            on_progress(min(so_far / total, 0.99), ", ".join(parts))
        elif d["status"] == "finished":
            done["bytes"] += d.get("total_bytes") or d.get("downloaded_bytes") or 0

    def pp_hook(d):
        if d["status"] == "started":
            on_processing()

    opts = {
        "outtmpl": os.path.join(folder, "%(title)s.%(ext)s"),
        "noplaylist": True,
        "windowsfilenames": True,  # evita caracteres que o Windows não aceita no nome
        "quiet": True,
        "noprogress": True,  # o progresso vai para a interface, não para o console
        "no_warnings": True,
        "no_color": True,
        "ffmpeg_location": BIN_DIR,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [pp_hook],
    }
    if mode == "video":
        opts.update({"format": choice["format"], "merge_output_format": "mp4"})
    else:
        fmt, quality = choice
        kbps, ffmpeg_args = AUDIO_PROFILES[fmt][quality]
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": fmt.lower(),
            "preferredquality": str(kbps),
        }]
        if ffmpeg_args:
            opts["postprocessor_args"] = {"extractaudio": ffmpeg_args}

    with YoutubeDL(opts) as ydl:
        result = ydl.extract_info(info["webpage_url"], download=True)
    downloads = result.get("requested_downloads") or []
    return downloads[0].get("filepath") if downloads else None
