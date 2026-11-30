# Componentes de terceiros

O app usa e distribui (dentro da pasta gerada pelo build) os componentes abaixo, cada um sob a sua licença.

| Componente | Uso | Licença |
|---|---|---|
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) e yt-dlp-ejs | extrai informações e baixa os vídeos | Unlicense |
| [FFmpeg](https://ffmpeg.org) (build "release essentials" do [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)) | junta vídeo e áudio e converte o áudio | GPL v3 ou posterior |
| [Deno](https://deno.com) | executa o JavaScript que o YouTube exige | MIT |
| [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) | interface | MIT |
| [Pillow](https://python-pillow.org) | miniaturas | HPND |

**FFmpeg:** os binários são distribuídos sem modificação. O código-fonte correspondente está em
https://ffmpeg.org/download.html e as builds, em https://www.gyan.dev/ffmpeg/builds/.

Antes de publicar o app para outras pessoas, confira as licenças atuais de cada componente.
