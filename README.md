# YT Downloader

App de desktop (Windows) para baixar vídeos e áudios do YouTube a partir de um link.
Mostra o tamanho estimado de cada resolução antes de baixar e tem uma aba só para áudio (MP3, M4A ou WAV).

## Como usar

1. Cole o link (o botão **Colar** já faz a busca).
2. Escolha a resolução na aba **Vídeo** ou o formato na aba **Áudio**.
3. Clique em **Baixar**. Dá para **Cancelar** durante o download.
4. Ao terminar, **Mostrar na pasta** abre o arquivo no Explorer.

## Como obter o aplicativo

### Opção A: sem instalar nada no seu PC (GitHub gera para você)

1. Envie **todos** os arquivos deste projeto para um repositório no GitHub, inclusive a pasta oculta `.github`.
2. Abra a aba **Actions**, escolha **Build Windows app** e clique em **Run workflow**.
3. Em cerca de 5 minutos, baixe **YT-Downloader-windows** em *Artifacts* e extraia o ZIP.
4. Dê dois cliques em `YT Downloader.exe`.

Para publicar em **Releases**, crie uma tag (por exemplo `v1.0.0`): o workflow anexa o ZIP sozinho.

### Opção B: em um PC com Python 3.10+ (marque "Add Python to PATH")

Dê dois cliques em `build.bat`. O app sai em `dist\YT Downloader\`.

### Rodar direto do código (para desenvolver)

```
pip install -r requirements.txt
python fetch_binaries.py
python app.py
```

## O que há de novo nesta versão

- **Deno embutido e `yt-dlp[default]`:** o YouTube exige um runtime JavaScript para listar todos os formatos; sem ele, o yt-dlp trata o suporte como obsoleto.
- Vídeos verticais (Shorts) mostram a resolução correta (1080p em vez de 1920p).
- Erros não travam mais o app: os botões sempre voltam ao normal.
- Download cancelável, progresso com velocidade e tempo restante, e aviso quando o FFmpeg está processando.
- FFmpeg e Deno são baixados com **verificação de SHA-256**.
- O app agora é uma **pasta** (não um único .exe): abre bem mais rápido, porque não precisa descompactar centenas de MB a cada início.

## Observações

- A pasta gerada fica grande (~300 MB), porque leva FFmpeg e Deno dentro.
- O Windows SmartScreen pode avisar "app desconhecido", porque o app não é assinado: *Mais informações > Executar assim mesmo*.
- Os tamanhos são **estimativas** feitas com os dados do próprio YouTube; o arquivo final pode variar um pouco.
- Acima de 1080p o YouTube usa VP9/AV1. O VLC abre sem problema; alguns players do Windows não.
- O yt-dlp vai dentro do app e o YouTube muda com frequência. Se os downloads começarem a falhar, gere o app de novo (o build pega o yt-dlp mais recente).
- Os bitrates de áudio ficam em `AUDIO_PROFILES`, no início do `core.py`.
- Use apenas em conteúdo que você tem direito de baixar.

## Estrutura

| Arquivo | Função |
|---|---|
| `app.py` | interface (CustomTkinter) |
| `core.py` | lógica: estimativas, extração e download |
| `fetch_binaries.py` | baixa FFmpeg e Deno para `bin/` |
| `build.bat` e `.github/workflows/build-exe.yml` | geram o app |
| `THIRD_PARTY_NOTICES.md` | licenças dos componentes embutidos |
