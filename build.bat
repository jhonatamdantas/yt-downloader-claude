@echo off
cd /d "%~dp0"
echo [1/3] Instalando dependencias...
python -m pip install -r requirements.txt pyinstaller
echo [2/3] Baixando FFmpeg e Deno...
python fetch_binaries.py
echo [3/3] Gerando o aplicativo...
python -m PyInstaller --noconfirm --onedir --windowed --name "YT Downloader" --collect-all customtkinter --collect-all yt_dlp_ejs --add-binary "bin\ffmpeg.exe;bin" --add-binary "bin\ffprobe.exe;bin" --add-binary "bin\deno.exe;bin" app.py
echo.
echo Pronto! Abra: dist\YT Downloader\YT Downloader.exe
pause
