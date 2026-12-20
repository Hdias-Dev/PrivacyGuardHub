# PrivacyGuard Hub
## RU

**Local Privacy & Anonymity Suite** — единый десктопный центр для самоаудита безопасности системы, цифровой гигиены и удобного запуска проверенных инструментов приватности на Windows 10/11 и Linux.

Утилита не обещает «магической невидимости» и не заменяет здравый смысл — вместо этого она собирает практические инструменты защиты в одном окне, честно подсвечивает слабые места и помогает держать под контролем собственные подключения, файлы и маршруты трафика.

## Основные возможности

- **Аудит утечек и сети.** Проверка внешнего IPv4/IPv6, ASN, используемых DNS-серверов и активных VPN-интерфейсов с предупреждениями о возможных утечках. Встроенный пассивный **Сторож VPN** отслеживает обрыв интерфейса или внезапную смену IP без вмешательства в системную таблицу маршрутизации.
- **Анализ портов и процессов.** Просмотр активных TCP/UDP соединений с привязкой к процессам (PID), поиск открытых listening-портов с оценкой риска (RDP, SMB, Telnet, VNC и др.) и read-only проверка статуса брандмауэра.
- **Каталог privacy-приложений (Apps Hub).** Подборка из 26+ проверенных open-source решений по 10 категориям — от браузеров (Tor Browser, Mullvad Browser, LibreWolf) и мессенджеров (SimpleX Chat, Signal) до шифрования (VeraCrypt, Cryptomator), очистки метаданных (ExifTool, MAT2) и изолированных ОС (Tails, Whonix, Qubes OS). Утилита определяет, какие программы установлены или запущены, позволяет безопасно их запускать и проверять контрольные суммы SHA-256 и PGP-подписи (`.asc`) скачанных установщиков.
- **Менеджер туннелей (`Proxy / VLESS / Xray`).** Компактное управление пользовательскими профилями (`HTTP`, `HTTPS`, `SOCKS5/5h`, `VLESS + TLS/REALITY` через внешний бинарник `Xray-core`) с назначением отдельного маршрута под каждое действие: проверку утечек, аудит TLS, мониторинг IP или запуск поддерживаемых программ. Конфигурация `Xray` передаётся строго через `stdin:` без записи ключей на диск, а профили хранятся в зашифрованном контейнере `AES-256-GCM`.
- **Проверка URL и TLS.** Офлайн-эвристика признаков фишинга (Punycode/IDN, гомоглифы, IP вместо домена, подозрительные поддомены) и проверка SSL/TLS-сертификата (версия протокола, издатель, срок действия) с удалённым DNS-резолвингом при работе через туннель.
- **Файлы и OPSEC.** Потоковое вычисление SHA-256/SHA-512 и удаление базовых метаданных изображений (EXIF/GPS) — а при наличии опциональных библиотек также PDF и DOCX — с сохранением очищенной копии без перезаписи оригинала.
- **Отчёты и индекс приватности.** Прозрачная оценка состояния системы (0–100), экспорт в JSON или Markdown и опциональное шифрование отчётов паролем (`.pghub.enc`).
- **Стартовый экран с подсказками.** Плавный экран загрузки с анимированным логотипом орла, отображением реальных шагов инициализации и короткими практическими советами по OPSEC и анонимности.

## Принципы безопасности

- **Глобальный `Offline-режим`** — одной кнопкой блокирует все внешние сетевые запросы (включая туннели).
- **Ноль телеметрии** — без аналитики, внешних шрифтов, CDN и скрытых автообновлений.
- **Никаких скрытых загрузок** — сторонние приложения и бинарник `Xray-core` не вшиваются в утилиту и не скачиваются молча.
- **Безопасность по умолчанию** — без `shell=True`, без хранения паролей и UUID в открытом виде, с фильтрацией чувствительных данных в локальных логах.

## Назначение и ограничения

PrivacyGuard Hub создан исключительно для легального самоаудита и защиты собственного устройства. В утилите нет инструментов для сканирования чужих сетей, обхода защиты или атак.

# US

**Local Privacy & Anonymity Suite** — a unified desktop hub for system security self-auditing, digital hygiene, and convenient launching of vetted privacy tools on Windows 10/11 and Linux.

It does not promise "magic invisibility" or replace common sense. Instead, it brings practical defensive tools together in a single window, honestly highlights weak spots, and helps you stay in control of your connections, files, and traffic routes.

## Key Features

- **Network & Leak Audit.** Checks external IPv4/IPv6 addresses, ASN, DNS servers in use, and active VPN interfaces, with warnings about potential leaks. A built-in passive **VPN Watchdog** monitors interface drops or sudden IP changes without modifying your system routing table.
- **Ports & Process Analysis.** Displays active TCP/UDP connections mapped to their processes (PID), finds open listening ports with risk ratings (RDP, SMB, Telnet, VNC, etc.), and performs a read-only check of firewall status.
- **Privacy Apps Hub.** A curated catalog of 26+ vetted open-source solutions across 10 categories — from browsers (Tor Browser, Mullvad Browser, LibreWolf) and messengers (SimpleX Chat, Signal) to encryption (VeraCrypt, Cryptomator), metadata removal (ExifTool, MAT2), and isolated operating systems (Tails, Whonix, Qubes OS). The utility detects which programs are installed or running, launches them safely, and verifies SHA-256 checksums and PGP signatures (`.asc`) for downloaded installers.
- **Tunnel Manager (`Proxy / VLESS / Xray`).** Compact management of custom profiles (`HTTP`, `HTTPS`, `SOCKS5/5h`, `VLESS + TLS/REALITY` via an external `Xray-core` binary) with per-action routing for leak checks, TLS audits, IP monitoring, or launching supported apps. Xray configs are passed strictly through `stdin:` without writing keys to disk, and profiles are stored in an encrypted `AES-256-GCM` container.
- **URL & TLS Inspector.** Offline phishing heuristics (Punycode/IDN, homoglyphs, IP addresses instead of domains, suspicious subdomains) and SSL/TLS certificate inspection (protocol version, issuer, expiration date) with remote DNS resolution when working through a tunnel.
- **Files & OPSEC.** Streaming SHA-256/SHA-512 checksum calculation and removal of basic image metadata (EXIF/GPS) — plus PDF and DOCX when optional libraries are installed — saving a clean copy without overwriting the original.
- **Reports & Privacy Score.** A transparent system rating (0–100), export to JSON or Markdown, and optional password-based report encryption (`.pghub.enc`).
- **Startup Screen with Tips.** A smooth loading screen featuring an animated eagle logo, live initialization steps, and short practical tips on OPSEC and anonymity.

## Security Principles

- **Global Offline Mode** — blocks all external network requests (including tunnels) with a single button.
- **Zero Telemetry** — no analytics, external fonts, CDNs, or hidden auto-updates.
- **No Hidden Downloads** — third-party applications and the `Xray-core` binary are never bundled into the utility or downloaded silently.
- **Secure by Default** — no `shell=True`, no plaintext storage of passwords or UUIDs, and filtering of sensitive data from local logs.

## Intended Use & Limitations

## Installation & Running (Linux)

### Prerequisites

- **Python 3.11+** with **Tkinter** support
- **Git**

Install the required system packages for your distribution:

**Arch Linux / Manjaro / EndeavourOS:**
```bash
sudo pacman -S --needed git python tk
```

**Ubuntu / Debian:**
```bash
sudo apt update && sudo apt install -y git python3 python3-venv python3-tk
```

**Fedora:**
```bash
sudo dnf install -y git python3 python3-tkinter
```

### Setup & Launch

1. Clone the repository and enter the project directory:
   ```bash
   git clone [https://github.com/Hdias-Dev/PrivacyGuardHub.git](https://github.com/Hdias-Dev/PrivacyGuardHub.git)
   cd PrivacyGuardHub
   ```

2. Create and activate a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Install Python dependencies:
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. Run the application:
   ```bash
   python main.py
   ```

For subsequent launches, just reactivate the environment and run the app:

```bash
cd PrivacyGuardHub
source .venv/bin/activate
python main.py
```

### Optional Dependencies

The core app runs without these, unlocking additional features when present:

- **PDF & DOCX metadata removal** (install inside the active `.venv`):
  ```bash
  pip install pypdf python-docx
  ```
- **PGP signature verification (`.asc`) & extended metadata inspection:**
  - Arch Linux: `sudo pacman -S --needed gnupg perl-image-exiftool`
  - Ubuntu / Debian: `sudo apt install -y gnupg libimage-exiftool-perl`
  - Fedora: `sudo dnf install -y gnupg2 perl-Image-ExifTool`
- **VLESS / Xray tunnels:** Install `Xray-core` separately from its official releases and set the path to the `xray` binary inside the app settings under **Tunnels & Routes**.

### Troubleshooting

- **`externally-managed-environment` (PEP 668):** Always install Python packages inside `.venv` rather than system-wide with `pip`.
- **`No module named '_tkinter'`:** Make sure the Tk package for your distro (`tk`, `python3-tk`, or `python3-tkinter`) is installed, then recreate `.venv` if needed.

## Installation & Running (Windows)

### Prerequisites

- **Windows 10 / 11**
- **Python 3.11+** (standard Windows installations include Tkinter)
- **Git**

Install Git and Python using `winget` in **PowerShell** (or download the official installers from `git-scm.com` and `python.org/downloads`):

```powershell
# Git
winget install --id Git.Git -e --source winget

# Python 3.13 (recommended for broad prebuilt wheel compatibility)
winget install -e --id Python.Python.3.13

# Or install the official Python Install Manager (latest Python runtime)
# winget install 9NQ7512CXL7T
```

> **Note:** Close and reopen PowerShell after installing so your `PATH` refreshes.

### Setup & Launch (PowerShell)

1. Clone the repository and enter the project directory:
   ```powershell
   git clone [https://github.com/Hdias-Dev/PrivacyGuardHub.git](https://github.com/Hdias-Dev/PrivacyGuardHub.git)
   cd PrivacyGuardHub
   ```

2. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   *(If you prefer **Command Prompt**, run `.venv\Scripts\activate.bat` instead.)*

3. Install Python dependencies:
   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

4. Run the application:
   ```powershell
   python main.py
   ```

For subsequent launches, just reactivate the virtual environment and run the app:

```powershell
cd PrivacyGuardHub
.\.venv\Scripts\Activate.ps1
python main.py
```

### Optional Dependencies

The core app runs without these, unlocking additional features when present:

- **PDF & DOCX metadata removal** (install inside the active `.venv`):
  ```powershell
  python -m pip install pypdf python-docx
  ```
- **PGP signature verification (`.asc`) via Gpg4win:**
  ```powershell
  winget install -e --id GnuPG.Gpg4win
  ```
- **Extended metadata inspection via ExifTool:**
  ```powershell
  winget install -e --id OliverBetz.ExifTool
  ```
- **VLESS / Xray tunnels:** Download `Xray-core` separately from its official releases and set the path to `xray.exe` inside the app settings under **Tunnels & Routes**.

### Troubleshooting

- **`Activate.ps1 cannot be loaded because running scripts is disabled`:** Run the following once in PowerShell to allow local scripts for your user account, then retry activation (or use Command Prompt):
  ```powershell
  Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
  ```
- **`python` opens the Microsoft Store:** Go to **Settings → Apps → Advanced app settings → App execution aliases** and turn off `python.exe` and `python3.exe`.
- **`python` or `git` is not recognized after `winget install`:** Close and reopen the terminal window so the updated `PATH` takes effect.
- **New `winget` commands not found:** Older Windows 10 builds may need **App Installer** installed or updated from the Microsoft Store.

## Building a Standalone Executable (PyInstaller)

You can package PrivacyGuard Hub into a standalone executable using **PyInstaller** so users do not need a Python installation.

> **Important:** PyInstaller cannot cross-compile between operating systems. Build the Windows `.exe` on **Windows** (or on a Windows CI runner such as GitHub Actions). Building on Linux produces a native Linux binary, not an `.exe`.

### 1. Prepare the Environment

Complete the **Setup & Launch** steps for your platform first, ensure `.venv` is activated, and install or update PyInstaller:

```powershell
# Windows (PowerShell)
python -m pip install --upgrade pyinstaller
```

```bash
# Linux
pip install --upgrade pyinstaller
```

### 2. Option A — Build Using the `.spec` File

If your repository includes `privacyguard.spec`, build directly from it:

```powershell
pyinstaller --noconfirm --clean privacyguard.spec
```

### 3. Option B — Build Manually (Windows `.exe`)

Run the following from the project root in **PowerShell** with `.venv` active:

```powershell
pyinstaller --noconfirm --clean --onefile --windowed --name PrivacyGuardHub `
  --add-data "data;data" `
  --hidden-import PIL._tkinter_finder `
  main.py
```

* **If you have an `assets/` folder** (e.g., `eagle_splash.gif`), append ``--add-data "assets;assets"`` to the command.
* **Custom app icon (optional):** add ``--icon "assets\icon.ico"`` if an icon file is present.
* **Faster startup (`--onedir`):** replace `--onefile` with `--onedir` to produce a folder with all libraries already extracted (recommended if `--onefile` startup feels slow).
* **Output location:** find the built app in `dist/PrivacyGuardHub.exe` (`--onefile`) or `dist/PrivacyGuardHub/` (`--onedir`).

*(In Command Prompt `cmd.exe`, replace the PowerShell backtick `` ` `` line continuations with `^`, or run the command on a single line.)*

### 4. Building a Standalone Binary on Linux

On Linux, the `--add-data` path separator is `:` instead of `;`:

```bash
pyinstaller --noconfirm --clean --onefile --windowed --name PrivacyGuardHub \
  --add-data "data:data" \
  --hidden-import PIL._tkinter_finder \
  main.py
```

*(Add `--add-data "assets:assets"` if your project contains an `assets/` directory.)*

The binary is saved to `dist/PrivacyGuardHub`.

### Notes & Troubleshooting

- **Third-party binaries are not bundled:** `Xray-core` and optional CLI tools (`gpg`, `exiftool`) are intentionally excluded from the build. Users configure their paths separately inside the app.
- **Keep data files clean:** Before distributing the build, remove `build/`, `dist/`, and verify no personal files (`config.json`, `tunnels.enc.json`, logs, or reports) are placed inside `data/` or `assets/`.
- **Missing CustomTkinter theme/font files:** Recent PyInstaller releases bundle CustomTkinter assets automatically via `pyinstaller-hooks-contrib`. If you use an older PyInstaller version and see a theme error, upgrade PyInstaller or add `--collect-data customtkinter`.
- **Debugging a crash on launch:** Temporarily remove `--windowed` and run the executable from a terminal so any Python traceback stays visible.
- **Antivirus false positives:** Unsigned `--onefile` PyInstaller executables are frequently flagged by Windows Defender or other scanners. Consider distributing `--onedir`, code-signing your release binary, or publishing SHA-256 checksums alongside GitHub Releases.
