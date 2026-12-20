# Переносимая сборка для Linux x86-64

Для запуска готовой программы см. [START.txt](START.txt). Этот каталог нужен только для пересборки. Сборка не скачивает интерпретатор и библиотеки.

Сценарий рассчитан на Linux x86-64, компилятор C и переносимый CPython 3.12 с заголовками, стандартной библиотекой, libpython3.12.so.1.0, libncursesw.so.6, Tcl/Tk 9 и относительным RPATH у расширений. Каталог лицензий должен содержать подкаталоги tk, tcl и ncurses. Используйте дистрибутив и библиотеки с подходящей для целевых систем версией glibc.

Создайте окружение с Python 3.12, установите зависимости из requirements.txt и дополнительные пакеты pypdf и python-docx. При сборке из одного окружения укажите один каталог site-packages в обоих параметрах. Если наборы разделены, --native должен содержать собранные для CPython 3.12 Pillow, lxml, cffi, cryptography и зависимости для обработки документов. Параметр --packages задаёт источник остальных пакетов, включая psutil с ABI3.

Выполните из корня проекта, указав свой путь к переносимому CPython. Выходной каталог должен быть новым.

```bash
PY_PREFIX=/opt/python312
SITE="$PWD/.venv/lib/python3.12/site-packages"
python3 packaging_linux/build.py --runtime "$PY_PREFIX" --packages "$SITE" --native "$SITE" --output build/linux/PrivacyGuardHub
build/linux/PrivacyGuardHub/PrivacyGuardHub --self-test
build/linux/PrivacyGuardHub/PrivacyGuardHub --smoke-test
tar -C build/linux -czf PrivacyGuardHub-linux-x64.tar.gz PrivacyGuardHub
```

Первая проверка работает без дисплея. Для второй требуется X11 или XWayland. Распространяйте каталог целиком, сохраняя разрешения на запуск.
