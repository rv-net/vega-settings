# Сборка exe

## 1. Просто скачать

Готовые сборки лежат в [Releases](https://github.com/rv-net/vega-settings/releases).
Собирать ничего не нужно.

## 2. Собрать одной командой

```powershell
pwsh -File tools\build_exe.ps1
```

Скрипт сам:

1. скачает PyInstaller в `build\pylib` — через `tools\fetch_wheels.py`, который
   берёт конкретные wheel-файлы по JSON API PyPI и распаковывает их. **pip не
   нужен**: в некоторых окружениях он зависает на разрешении зависимостей;
2. сгенерирует ресурс версии (`tools\make_version_info.py`);
3. соберёт две портативные папки в `dist\`.

Заставка — готовый файл `assets\splash.png` в репозитории, никаких
зависимостей для сборки она не требует. Перерисовать её можно через
`tools\make_splash.py` (нужен Pillow).

Если pip у вас работает нормально, можно поставить зависимости им:

```powershell
python -m pip install --target build\pylib -r requirements-build.txt
```

Версии в `requirements-build.txt` зафиксированы — те же, которыми собраны
релизы.

### Результат

| файл | как собирается |
|---|---|
| `dist\VegaSettings\VegaSettings.exe` | `--onedir --windowed` |
| `dist\vsf\vsf.exe` | `--onedir --console` |
| `dist\VegaSettings.exe` | только с ключом `-Onefile`: `--onefile --windowed --splash` |

Версия берётся из `vsf_tool/version.py` и попадает и в `--version`, и в ресурс
версии Windows (свойства exe → «Подробно»).

## 3. Вручную, без наших скриптов

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --onedir --windowed --name VegaSettings `
    --version-file build\version_info.txt --paths . vsf_gui.pyw
```

Полезно знать:

* **onefile** распаковывается в `%TEMP%` при старте. Если запись туда запрещена
  (политика, антивирус, корпоративный образ), exe падает с «Could not create
  temporary directory» — поэтому в релизах только onedir-сборки, а `-Onefile`
  остаётся опцией для тех, у кого `%TEMP%` рабочий;
* **заставка** (`--splash`) требует `pyi_splash`, который PyInstaller вкладывает
  в сборку. Приложение закрывает заставку само, но только если переменная
  `_PYI_SPLASH_IPC` присутствует — иначе в сборке без заставки модуль падает
  при импорте и оконный процесс умирает молча;
* `--version-file` — обычный `VSVersionInfo`, генерируется
  `tools\make_version_info.py`.

## 4. Автоматически через GitHub Actions

Workflow `.github/workflows/release.yml` запускается по пушу тега `v*`
(или вручную) и:

1. прогоняет `python -m unittest discover -s tests`;
2. собирает обе папки тем же `tools/build_exe.ps1`;
3. пакует их в zip;
4. прикладывает файлы к релизу тега (`gh release upload --clobber`).

Выпустить новую версию:

```powershell
# 1. поднять версию в vsf_tool/version.py, дописать CHANGELOG.md
git commit -am "v0.3.0"
git tag v0.3.0
git push origin main --tags
```

Дальше всё сделает CI.

## 5. Требования

* Windows x64;
* Python 3.8+ (для сборки — 3.12 рекомендуется);
* ~200 МБ на диске под `build\` во время сборки.

## 6. Вспомогательные скрипты (`tools\`)

| файл | зачем |
|---|---|
| `build_exe.ps1` | сборка exe (`-Onefile` — ещё и однофайловый вариант) |
| `fetch_wheels.py` | качает PyInstaller в `build\pylib` без pip |
| `make_version_info.py` | ресурс версии для exe (`build\version_info.txt`) |
| `make_splash.py` | перерисовывает `assets\splash.png` (нужен Pillow) |
| `make_screenshot.ps1` | снимок окна для `docs\screenshot.png`; файл задаётся `-Source` |
| `gen_names.py` | `tools\id_names.txt` → `vsf_tool\names.py` |
| `gen_table.py` | `vsf_tool\names.py` → `docs\NAMES.md` |
| `gen_sizes.py` | собирает наблюдаемые размеры и наборы значений → `vsf_tool\sizes.py` |
| `selftest.py` | проверки на реальных дампах (нужен `*.vsf`) |
| `gui_smoke.py` | автопрогон GUI без человека |

Все они сами переходят в корень репозитория, поэтому запускать можно из любой
папки: `python tools\selftest.py`.

## 7. Если что-то не собирается

| симптом | причина |
|---|---|
| `UnicodeEncodeError` в служебных скриптах | stdout не UTF-8; все скрипты сборки печатают только ASCII, но сторонние — нет. Запустите `set PYTHONIOENCODING=utf-8` |
| `fetch_wheels.py` не может достучаться до PyPI | нет сети; поставьте зависимости заранее через `pip install --target build\pylib -r requirements-build.txt` |
| exe стартует и сразу закрывается | почти всегда `%TEMP%`: нет прав/места. Используйте onedir-сборку |
| `python tools\selftest.py` не находит файлы | передайте путь явно: `python tools\selftest.py ..\dump.vsf` |

## Статистика проекта

Скачивания релизов видны на странице релиза и в API:

```powershell
gh api repos/rv-net/vega-settings/releases --jq '.[] | .tag_name, (.assets[] | "  \(.name): \(.download_count)")'
```

Просмотры, клоны и переходы — Insights → Traffic. GitHub хранит их только
**14 дней**, дальше история обнуляется. Счётчики скачиваний живут столько же,
сколько сам релиз: при удалении файла статистика пропадает.
