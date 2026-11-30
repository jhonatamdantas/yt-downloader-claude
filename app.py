"""YT Downloader - UI (CustomTkinter). All logic lives in core.py."""
import io
import os
import queue
import subprocess
import sys
import threading
import urllib.request

import customtkinter as ctk
from PIL import Image
from tkinter import filedialog

import core

# No .exe sem console (--windowed) stdout/stderr são None; um destino falso evita erros de escrita
for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w"))

# Design: grafite com uma única cor de destaque (vermelho suave)
BG, SURFACE, SURFACE_HI, BORDER = "#1A1B1F", "#23252B", "#2C2F36", "#3A3D46"
TEXT, MUTED = "#E8E9EC", "#8C909A"
ACCENT, ACCENT_HOVER, ACCENT_SOFT = "#FF6B6B", "#F25555", "#3A2427"
OK, WARN = "#5FD4A0", "#FFB454"
FONT = "Segoe UI"  # fonte padrão do Windows
THUMB_SIZE = (160, 90)


def make_button(parent, text, command, primary=False, **kwargs):
    """Botão no padrão do app: principal (vermelho) ou secundário (grafite)."""
    if primary:
        colors = dict(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#1A0D0D")
    else:
        colors = dict(fg_color=SURFACE_HI, hover_color=BORDER, text_color=TEXT)
    return ctk.CTkButton(parent, text=text, command=command, corner_radius=10,
                         font=(FONT, 13, "bold" if primary else "normal"), **colors, **kwargs)


def crop_16_9(img):
    """Miniaturas do YouTube costumam ter faixas pretas; o corte central remove."""
    w, h = img.size
    target_h = int(w * 9 / 16)
    if target_h < h:
        top = (h - target_h) // 2
        return img.crop((0, top, w, top + target_h))
    return img


def reveal_in_folder(path, folder):
    """Abre a pasta (e seleciona o arquivo, no Windows)."""
    if sys.platform == "win32":
        if path and os.path.exists(path):
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        else:
            os.startfile(folder)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", folder])
    else:
        subprocess.Popen(["xdg-open", folder])


class OptionRow(ctk.CTkFrame):
    """Linha clicável de opção: título e detalhe à esquerda, tamanho estimado à direita."""

    def __init__(self, parent, title, detail, size_text, selected, on_click):
        super().__init__(parent, corner_radius=10, border_width=1)
        self.columnconfigure(0, weight=1)
        widgets = [self]
        title_lbl = ctk.CTkLabel(self, text=title, anchor="w", font=(FONT, 14, "bold"),
                                 text_color=TEXT)
        title_lbl.grid(row=0, column=0, sticky="w", padx=(14, 8), pady=(8, 0 if detail else 8))
        widgets.append(title_lbl)
        if detail:
            detail_lbl = ctk.CTkLabel(self, text=detail, anchor="w", font=(FONT, 12),
                                      text_color=MUTED)
            detail_lbl.grid(row=1, column=0, sticky="w", padx=(14, 8), pady=(0, 8))
            widgets.append(detail_lbl)
        size_lbl = ctk.CTkLabel(self, text=size_text, font=(FONT, 14), text_color=MUTED)
        size_lbl.grid(row=0, column=1, rowspan=2, sticky="e", padx=14)
        widgets.append(size_lbl)
        for w in widgets:  # o clique vale em qualquer parte da linha
            w.bind("<Button-1>", lambda _e: on_click())
        self.set_selected(selected)

    def set_selected(self, selected):
        self.configure(fg_color=ACCENT_SOFT if selected else SURFACE,
                       border_color=ACCENT if selected else BORDER)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        self.title("YT Downloader")
        self.geometry("780x760")
        self.minsize(700, 700)
        self.configure(fg_color=BG)

        self.info = None
        self.video_options = []
        self.video_index = 0
        self.audio_quality = "best"
        self.video_rows, self.audio_rows = [], []
        self.audio_format = ctk.StringVar(value="MP3")
        self.folder = ctk.StringVar(value=os.path.join(os.path.expanduser("~"), "Downloads"))
        self.busy = False          # buscando ou baixando
        self.downloading = False   # só baixando (o botão vira "Cancelar")
        self.cancel_event = threading.Event()
        self.last_file = None
        # As threads nunca mexem na tela: elas enviam eventos por esta fila
        self.events = queue.Queue()

        self._build_ui()
        missing = core.missing_tools()
        if missing:
            self._set_status(f"Faltam ferramentas: {', '.join(missing)}. "
                             "Rode fetch_binaries.py (veja o README).", WARN)
        self.after(60, self._poll)

    # ---------- Construção da interface ----------
    def _build_ui(self):
        ctk.CTkLabel(self, text="YT Downloader", font=(FONT, 26, "bold"), text_color=TEXT
                     ).pack(anchor="w", padx=28, pady=(18, 0))
        ctk.CTkLabel(self, text="Cole o link de um vídeo do YouTube e escolha como baixar.",
                     font=(FONT, 13), text_color=MUTED).pack(anchor="w", padx=28, pady=(0, 10))

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=28)
        self.url_entry = ctk.CTkEntry(row, height=46, corner_radius=10, fg_color=SURFACE,
                                      border_width=1, border_color=BORDER, text_color=TEXT,
                                      font=(FONT, 13), placeholder_text="https://www.youtube.com/watch?v=...")
        self.url_entry.pack(side="left", fill="x", expand=True)
        self.url_entry.bind("<Return>", lambda _e: self.search())
        make_button(row, "Colar", self.paste, width=76, height=46).pack(side="left", padx=(8, 0))
        self.search_btn = make_button(row, "Buscar", self.search, primary=True, width=92, height=46)
        self.search_btn.pack(side="left", padx=(8, 0))

        # Cartão do vídeo: miniatura, título, canal e duração
        card = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=14)
        card.pack(fill="x", padx=28, pady=(12, 0))
        self.thumb = ctk.CTkLabel(card, text="", width=THUMB_SIZE[0], height=THUMB_SIZE[1],
                                  fg_color=SURFACE_HI, corner_radius=8)
        self.thumb.pack(side="left", padx=12, pady=12)
        col = ctk.CTkFrame(card, fg_color="transparent")
        col.pack(side="left", fill="both", expand=True, padx=(0, 14))
        self.title_lbl = ctk.CTkLabel(col, text="Nenhum vídeo carregado", anchor="w",
                                      justify="left", wraplength=470, font=(FONT, 15, "bold"),
                                      text_color=TEXT)
        self.title_lbl.pack(anchor="w", pady=(12, 4))
        self.channel_lbl = ctk.CTkLabel(col, text="Cole um link e clique em Buscar.", anchor="w",
                                        font=(FONT, 12), text_color=MUTED)
        self.channel_lbl.pack(anchor="w")
        self.duration_lbl = ctk.CTkLabel(col, text="", anchor="w", font=(FONT, 12),
                                         text_color=MUTED)
        self.duration_lbl.pack(anchor="w")

        # Rodapé (pasta, botão principal, progresso e status): empacotado antes das abas,
        # senão o Tk corta o fim da janela quando ela é baixa
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(side="bottom", fill="x")
        folder_row = ctk.CTkFrame(footer, fg_color="transparent")
        folder_row.pack(fill="x", padx=28)
        ctk.CTkEntry(folder_row, textvariable=self.folder, height=38, corner_radius=10,
                     fg_color=SURFACE, border_width=1, border_color=BORDER, text_color=MUTED,
                     font=(FONT, 12)).pack(side="left", fill="x", expand=True)
        make_button(folder_row, "Alterar pasta", self.choose_folder, width=116, height=38
                    ).pack(side="left", padx=(8, 0))

        self.download_btn = make_button(footer, "Baixar", self.on_download_click, primary=True,
                                        height=48, state="disabled")
        self.download_btn.configure(font=(FONT, 15, "bold"), corner_radius=12)
        self.download_btn.pack(fill="x", padx=28, pady=(10, 8))
        self.progress = ctk.CTkProgressBar(footer, height=8, progress_color=ACCENT,
                                           fg_color=SURFACE_HI)
        self.progress.set(0)
        self.progress.pack(fill="x", padx=28)
        status_row = ctk.CTkFrame(footer, fg_color="transparent")
        status_row.pack(fill="x", padx=28, pady=(6, 12))
        self.status = ctk.CTkLabel(status_row, text="", font=(FONT, 12), text_color=MUTED,
                                   anchor="w", justify="left", wraplength=560)
        self.status.pack(side="left", fill="x", expand=True)
        self.reveal_btn = make_button(status_row, "Mostrar na pasta", self.reveal, width=140,
                                      height=30)  # só aparece quando o download termina

        # Abas: vídeo e áudio
        self.tabs = ctk.CTkTabview(
            self, fg_color=SURFACE, corner_radius=14, text_color=TEXT,
            segmented_button_fg_color=SURFACE, segmented_button_selected_color=SURFACE_HI,
            segmented_button_selected_hover_color=SURFACE_HI,
            segmented_button_unselected_color=SURFACE,
            segmented_button_unselected_hover_color=SURFACE_HI, height=120)
        self.tabs.pack(fill="both", expand=True, padx=28, pady=12)
        self.tabs.add("Vídeo")
        self.tabs.add("Áudio")

        self.video_list = ctk.CTkScrollableFrame(self.tabs.tab("Vídeo"), fg_color="transparent")
        self.video_list.pack(fill="both", expand=True)

        audio_tab = self.tabs.tab("Áudio")
        format_row = ctk.CTkFrame(audio_tab, fg_color="transparent")
        format_row.pack(fill="x", pady=(6, 0))
        ctk.CTkLabel(format_row, text="Formato do arquivo", font=(FONT, 12), text_color=MUTED
                     ).pack(side="left", padx=(2, 12))
        ctk.CTkSegmentedButton(
            format_row, values=list(core.AUDIO_PROFILES), variable=self.audio_format,
            command=lambda _v: self._render_audio_options(), selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER, unselected_color=SURFACE_HI,
            unselected_hover_color=BORDER, text_color=TEXT, height=34).pack(side="left")
        self.audio_list = ctk.CTkFrame(audio_tab, fg_color="transparent")
        self.audio_list.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(audio_tab, anchor="w", font=(FONT, 12), text_color=MUTED,
                     text="Os tamanhos são estimativas. O arquivo final pode variar um pouco."
                     ).pack(anchor="w", pady=(6, 0))
        self._render_video_options()
        self._render_audio_options()

    # ---------- Opções ----------
    @staticmethod
    def _clear(frame):
        for child in frame.winfo_children():
            child.destroy()

    def _render_video_options(self):
        self._clear(self.video_list)
        self.video_rows = []
        if not self.video_options:
            ctk.CTkLabel(self.video_list, text="As resoluções aparecem aqui depois de buscar um link.",
                         text_color=MUTED, font=(FONT, 13)).pack(pady=28)
            return
        for i, opt in enumerate(self.video_options):
            detail = (f"{opt['codec']}, abre em qualquer player" if opt["compatible"]
                      else f"{opt['codec']}, pode exigir o VLC" if opt["codec"] else "")
            row = OptionRow(self.video_list, opt["label"], detail, core.fmt_size(opt["size"]),
                            i == self.video_index, lambda i=i: self._select_video(i))
            row.pack(fill="x", pady=3, padx=2)
            self.video_rows.append(row)

    def _select_video(self, index):
        self.video_index = index
        for i, row in enumerate(self.video_rows):
            row.set_selected(i == index)

    def _render_audio_options(self):
        self._clear(self.audio_list)
        self.audio_rows = []
        fmt = self.audio_format.get()
        duration = self.info.get("duration") if self.info else 0
        for quality in ("best", "simple"):
            size = core.fmt_size(core.audio_estimate(fmt, quality, duration)) if self.info else "-"
            row = OptionRow(self.audio_list, core.AUDIO_LABELS[quality],
                            core.describe_audio(fmt, quality), size,
                            quality == self.audio_quality, lambda q=quality: self._select_audio(q))
            row.pack(fill="x", pady=3)
            self.audio_rows.append((quality, row))

    def _select_audio(self, quality):
        self.audio_quality = quality
        for q, row in self.audio_rows:
            row.set_selected(q == quality)

    # ---------- Ações do usuário ----------
    def paste(self):
        try:
            text = self.clipboard_get().strip()
        except Exception:  # área de transferência vazia ou com outro tipo de dado
            return
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, text)
        if text.startswith("http"):
            self.search()  # colou um link: já busca, poupa um clique

    def choose_folder(self):
        chosen = filedialog.askdirectory(initialdir=self.folder.get())
        if chosen:
            self.folder.set(os.path.normpath(chosen))

    def reveal(self):
        reveal_in_folder(self.last_file, self.folder.get())

    def search(self):
        url = self.url_entry.get().strip()
        if self.busy or not url:
            return
        self.busy = True
        self.search_btn.configure(state="disabled")
        self.download_btn.configure(state="disabled")
        self.reveal_btn.pack_forget()
        self.progress.set(0)
        self._set_status("Buscando informações do vídeo...")
        threading.Thread(target=self._search_worker, args=(url,), daemon=True).start()

    def on_download_click(self):
        if self.downloading:  # o botão virou "Cancelar"
            self.cancel_event.set()
            self.download_btn.configure(state="disabled")
            self._set_status("Cancelando...")
            return
        if self.busy or not self.info:
            return
        if self.tabs.get() == "Vídeo":
            if not self.video_options:
                self._set_status("Nenhuma resolução disponível para este vídeo.", WARN)
                return
            mode, choice = "video", self.video_options[self.video_index]
        else:
            mode, choice = "audio", (self.audio_format.get(), self.audio_quality)
        self.busy = self.downloading = True
        self.cancel_event.clear()
        self.search_btn.configure(state="disabled")
        self.reveal_btn.pack_forget()
        self.progress.set(0)
        self._set_download_button(cancel=True)
        self._set_status("Iniciando download...")
        threading.Thread(target=self._download_worker, args=(mode, choice, self.folder.get()),
                         daemon=True).start()

    # ---------- Threads (só enviam eventos, nunca mexem na tela) ----------
    def _search_worker(self, url):
        try:
            info = core.fetch_info(url)
            thumb = None
            try:  # a miniatura é opcional: se falhar, segue sem ela
                request = urllib.request.Request(info["thumbnail"], headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(request, timeout=10) as resp:
                    thumb = crop_16_9(Image.open(io.BytesIO(resp.read())).convert("RGB"))
            except Exception:
                pass
            self.events.put(("info", info, thumb))
        except Exception as exc:
            self.events.put(("error", core.friendly_error(exc, "Não foi possível ler o link.")))

    def _download_worker(self, mode, choice, folder):
        try:
            os.makedirs(folder, exist_ok=True)
            path = core.download(
                self.info, folder, mode, choice,
                on_progress=lambda frac, text: self.events.put(("progress", frac, text)),
                on_processing=lambda: self.events.put(("processing",)),
                cancel_event=self.cancel_event)
            self.events.put(("done", path))
        except core.Cancelled:
            self.events.put(("cancelled",))
        except Exception as exc:
            if self.cancel_event.is_set():  # o yt-dlp pode embrulhar o cancelamento em outro erro
                self.events.put(("cancelled",))
            else:
                self.events.put(("error", core.friendly_error(exc, "O download falhou.")))

    # ---------- Eventos recebidos das threads ----------
    def _poll(self):
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.after(60, self._poll)

    def _handle(self, event):
        kind = event[0]
        if kind == "info":
            self._show_info(event[1], event[2])
        elif kind == "progress":
            self.progress.set(event[1])
            self._set_status(f"Baixando {int(event[1] * 100)}%: {event[2]}")
        elif kind == "processing":  # FFmpeg trabalhando: não dá mais para cancelar
            self.download_btn.configure(state="disabled")
            self.progress.configure(mode="indeterminate")
            self.progress.start()
            self._set_status("Processando com o FFmpeg...")
        elif kind == "done":
            self.last_file = event[1]
            self._finish()
            self.progress.set(1)
            self._set_status("Concluído. Arquivo salvo na pasta escolhida.", OK)
            self.reveal_btn.pack(side="right")
        elif kind == "cancelled":
            self._finish()
            self.progress.set(0)
            self._set_status("Download cancelado.")
        elif kind == "error":
            self._finish()
            self._set_status(event[1], WARN)

    def _show_info(self, info, thumb):
        self.info = info
        self.video_options = core.build_video_options(info)
        self.video_index = core.default_video_index(self.video_options)
        title = info.get("title", "Sem título")
        self.title_lbl.configure(text=title if len(title) <= 100 else title[:97] + "...")
        self.channel_lbl.configure(text=info.get("uploader") or "Canal desconhecido")
        self.duration_lbl.configure(text=f"{core.fmt_duration(info.get('duration'))} de duração")
        if thumb:
            img = ctk.CTkImage(light_image=thumb, dark_image=thumb, size=THUMB_SIZE)
            self.thumb.configure(image=img)
            self.thumb.image = img  # evita o coletor de lixo apagar a imagem
        self._render_video_options()
        self._render_audio_options()
        self._finish()
        self._set_status("Escolha a qualidade e clique em Baixar.")

    def _finish(self):
        """Volta tudo ao estado de repouso (depois de buscar, baixar, cancelar ou errar)."""
        self.busy = self.downloading = False
        self.progress.stop()
        self.progress.configure(mode="determinate")
        self.search_btn.configure(state="normal")
        self._set_download_button(cancel=False)
        self.download_btn.configure(state="normal" if self.info else "disabled")

    def _set_download_button(self, cancel):
        if cancel:
            self.download_btn.configure(text="Cancelar", fg_color=SURFACE_HI, hover_color=BORDER,
                                        text_color=ACCENT, state="normal")
        else:
            self.download_btn.configure(text="Baixar", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                        text_color="#1A0D0D")

    def _set_status(self, text, color=MUTED):
        self.status.configure(text=text, text_color=color)


if __name__ == "__main__":
    App().mainloop()
