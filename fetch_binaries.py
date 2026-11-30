"""Baixa FFmpeg e Deno para a pasta bin/ (o build embute os dois), conferindo o SHA-256."""
import hashlib
import io
import os
import re
import urllib.request
import zipfile

FFMPEG = ("https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
          "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip.sha256")
DENO = ("https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip",
        "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip.sha256sum")


def get(url):
    with urllib.request.urlopen(url, timeout=180) as resp:
        return resp.read()


def verified_zip(url, checksum_url):
    # Busca o checksum ANTES do zip (um hash baixado depois, da mesma fonte, não prova nada)
    text = get(checksum_url).decode("utf-8", "ignore")
    match = re.search(r"\b[0-9a-fA-F]{64}\b", text)  # aceita os dois formatos de arquivo
    if not match:
        raise SystemExit(f"Checksum não encontrado em {checksum_url}")
    data = get(url)
    if hashlib.sha256(data).hexdigest().lower() != match.group(0).lower():
        raise SystemExit(f"O checksum de {url} não confere. Abortando.")
    return zipfile.ZipFile(io.BytesIO(data))


def fetch(label, source, wanted, only_bin_dir=False):
    if all(os.path.exists(os.path.join("bin", n)) for n in wanted):
        print(f"{label} já está em bin/.")
        return
    print(f"Baixando {label}, aguarde...")
    zf = verified_zip(*source)
    for name in zf.namelist():
        base = os.path.basename(name)
        if base in wanted and (not only_bin_dir or "/bin/" in name):
            with open(os.path.join("bin", base), "wb") as out:
                out.write(zf.read(name))
    print(f"{label} pronto (checksum conferido).")


os.makedirs("bin", exist_ok=True)
fetch("FFmpeg", FFMPEG, ("ffmpeg.exe", "ffprobe.exe"), only_bin_dir=True)
fetch("Deno", DENO, ("deno.exe",))
