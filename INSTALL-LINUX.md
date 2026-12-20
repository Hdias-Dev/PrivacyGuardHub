# PrivacyGuard Hub для Linux

## Переносимая сборка x86-64

Требуются glibc 2.34 или новее и графический сеанс X11 либо Wayland с XWayland. В папке с архивом выполните от обычного пользователя в новом каталоге

~~~bash
tar -xzf PrivacyGuardHub-1.10.0-linux-x64.tar.gz
cd PrivacyGuardHub
./PrivacyGuardHub
~~~

Команда `./PrivacyGuardHub --self-test` проверяет встроенные компоненты без подключения к сети и без дисплея. Для готовой сборки не требуется устанавливать Python или выполнять следующие шаги.

## Установка из исходников

Нужны графический сеанс, Python 3.11 или новее и Tk. Загрузка пакетов требует интернета. Сам Hub при первом запуске работает в Offline. Выполняйте только блок своего дистрибутива.

## Arch Linux и Manjaro

~~~bash
sudo pacman -Syu --needed python python-pip tk unzip
~~~

## Debian 12+, Ubuntu 24.04+ и Linux Mint 22+

~~~bash
sudo apt update
sudo apt install python3 python3-venv python3-tk python3-pip unzip
~~~

## Fedora

~~~bash
sudo dnf install python3 python3-tkinter python3-pip unzip
~~~

## Распаковка и запуск

Если исходники уже находятся в ~/privacyguard_hub, пропустите распаковку. Для нового архива откройте терминал в папке, где лежит ZIP.

~~~bash
unzip -n PrivacyGuardHub-1.10.0-source.zip -d "$HOME"
~~~

В каталоге с существующей версией команда с -n оставит старые файлы. Для обновления используйте отдельную пустую папку.

~~~bash
cd "$HOME/privacyguard_hub"
python3 --version
bash install_linux.sh --documents
.venv/bin/python main.py
~~~

Для базовой установки без PDF и DOCX используйте вместо третьей команды следующую.

~~~bash
bash install_linux.sh
~~~

Сценарий создаёт виртуальное окружение и пользовательский ярлык PrivacyGuard Hub. Запускайте сценарий без sudo. Если используется другой интерпретатор Python, укажите его явно.

~~~bash
PYTHON=python3.12 bash install_linux.sh --documents
~~~

При ошибке libtk8.6.so проверьте, что пакеты Tk и Python установлены из совместимых репозиториев и система полностью обновлена. В сеансе Wayland для Tk 8.6 может понадобиться XWayland.

## Установка программ из каталога

В Online откройте каталог и нажмите «Скачать и установить». Для ранее скачанного файла нажмите «Установить из файла» на карточке нужной программы. Если нет эталонного SHA-256, Hub покажет сумму для сверки с издателем и попросит подтвердить запуск.

- Arch и Manjaro используют pacman для .pkg.tar.zst и .pkg.tar.xz.
- Debian, Ubuntu и Mint используют dpkg для .deb.
- Fedora и совместимые дистрибутивы используют rpm для .rpm.

Для системной установки нужен pkexec и работающий графический агент polkit. Пароль вводится в системном окне. При отсутствии зависимостей dpkg или rpm могут вернуть ошибку. Пакеты, предназначенные для других дистрибутивов или архитектур, могут не подойти.

AppImage и поддерживаемые переносимые архивы устанавливаются для текущего пользователя в ~/.local/share/privacyguard-hub/applications при стандартном XDG_DATA_HOME. После установки открыть приложение можно из его карточки.

## Необязательные GnuPG и ExifTool

Arch Linux и Manjaro

~~~bash
sudo pacman -S --needed gnupg perl-image-exiftool
~~~

Debian и Ubuntu

~~~bash
sudo apt install gnupg libimage-exiftool-perl
~~~

Fedora

~~~bash
sudo dnf install gnupg2 perl-Image-ExifTool
~~~

Путь к отдельно установленному Xray задаётся в настройках. Hub не скачивает и не устанавливает Xray.

## Проверка и повторный запуск

~~~bash
cd "$HOME/privacyguard_hub"
.venv/bin/python -m pip check
.venv/bin/python main.py --smoke-test
.venv/bin/python main.py
~~~

Самопроверка в графическом сеансе открывает окно, переключает 14 экранов, имитирует прокрутку каталога колёсиком и закрывает окно. Код 0 означает успех. Для повторного запуска достаточно последней команды из папки проекта или ярлыка.

## Удаление с сохранением пользовательских данных

Закройте приложение. Удалите ярлык, затем переместите папку проекта с виртуальным окружением в корзину. Перед удалением проверьте, не сохраняли ли вы отчёты вручную внутри папки проекта.

~~~bash
rm -f -- "${XDG_DATA_HOME:-$HOME/.local/share}/applications/privacyguard-hub.desktop"
~~~

Если XDG_DATA_HOME не задан, используйте путь ~/.local/share/applications/privacyguard-hub.desktop. Конфигурация и зашифрованные профили по умолчанию остаются в ~/.config/privacyguard-hub, отчёты в ~/.local/share/privacyguard-hub, локальный журнал в ~/.local/state/privacyguard-hub.

## Уведомления автозагрузки

В приложении включите «Автозагрузка → Наблюдать» и «Уведомления ОС». Первый снимок создаётся без предупреждений. Для внешних уведомлений требуется notify-send и работающая служба уведомлений рабочего стола. В Arch с Hyprland можно использовать уже настроенные mako или SwayNotificationCenter. При отсутствии внешних уведомлений баннер и история в Hub остаются доступны. На Debian и Ubuntu notify-send входит в пакет libnotify-bin, на Arch и Fedora в libnotify.
