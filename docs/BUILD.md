# Сборка exe

Три способа, от простого к «с нуля».

## 1. Просто скачать

Готовые сборки лежат в [Releases](https://github.com/rv-net/vega-settings/releases).
Собирать ничего не нужно.

## 2. Собрать одной командой

```powershell
pwsh -File build_exe.ps1
```

Скрипт сам:

1. скачает PyInstaller в `build\pylib` — через `fetch_wheels.py`, который берёт
   конкретные wheel-файлы по JSON API PyPI и распаковывает их. **pip не нужен**:
   в некоторых окружениях он зависает на разрешении зависимостей;
2. сгенерирует ресурс версии (`make_version_info.py`);
3. соберёт две портативные папки в `dist\`.

Заставка — готовый файл `assets\splash.png` в репозитории, никаких
зависимостей для сборки она не требует. Перерисовать её можно через
`make_splash.py` (нужен Pillow).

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
python -m PyInstaller --noconfirm --onefile --windowed --name VegaSettings `
    --version-file build\version_info.txt --paths . vsf_gui.pyw
```

Полезно знать:

* **заставка** (`--splash`) требует `pyi_splash`, который PyInstaller вкладывает
  в сборку. Приложение закрывает заставку само, но только если переменная
  `_PYI_SPLASH_IPC` присутствует — иначе в сборке без заставки модуль падает
  при импорте и оконный процесс умирает молча;
* **onefile** распаковывается в `%TEMP%` при старте. Если запись туда запрещена
  (политика, антивирус, корпоративный образ), exe падает с «Could not create
  temporary directory» — поэтому в релизах только onedir-сборки, а `-Onefile`
  остаётся опцией для тех, у кого `%TEMP%` рабочий;
* `--version-file` — обычный `VSVersionInfo`, генерируется
  `make_version_info.py`.

## 4. Автоматически через GitHub Actions

Workflow `.github/workflows/release.yml` запускается по пушу тега `v*`
(или вручную) и:

1. прогоняет `python -m unittest discover -s tests`;
2. собирает все три exe тем же `build_exe.ps1`;
3. пакует портативную сборку в zip;
4. прикладывает файлы к релизу тега (`gh release upload --clobber`).

Выпустить новую версию:

```powershell
# 1. поднять версию в vsf_tool/version.py, дописать CHANGELOG.md
git commit -am "v0.2.0"
git tag v0.2.0
git push origin main --tags
```

Дальше всё сделает CI.

## Требования

* Windows x64;
* Python 3.8+ (для сборки — 3.12 рекомендуется);
* ~200 МБ на диске под `build\` во время сборки.

## Если что-то не собирается

| симптом | причина |
|---|---|
| `UnicodeEncodeError` в служебных скриптах | stdout не UTF-8; все скрипты сборки печатают только ASCII, но сторонние — нет. Запустите `set PYTHONIOENCODING=utf-8` |
| `fetch_wheels.py` не может достучаться до PyPI | нет сети; поставьте зависимости заранее через `pip install --target build\pylib -r requirements-build.txt` |
| exe стартует и сразу закрывается | почти всегда `%TEMP%`: нет прав/места. Проверьте onedir-сборку |



## Вспомогательные скрипты

Всё, что лежит в корне, кроме самого пакета:

| файл | зачем |
|---|---|
| `build_exe.ps1` | сборка exe (`-Onefile` — ещё и однофайловый вариант) |
| `fetch_wheels.py` | качает PyInstaller в `build\pylib` без pip |
| `make_version_info.py` | ресурс версии для exe (`build\version_info.txt`) |
| `make_splash.py` | перерисовывает `assets\splash.png` (нужен Pillow) |
| `make_screenshot.ps1` | снимок окна для `docs\screenshot.png`; файл задаётся `-Source` |
| `gen_names.py` | `id_names.txt` → `vsf_tool\names.py` |
| `gen_table.py` | `vsf_tool\names.py` → `docs\NAMES.md` |
| `selftest.py` | проверки на реальных дампах (нужен `*.vsf`) |
| `gui_smoke.py` | автопрогон GUI без человека |
| `tests\` | 25 юнит-тестов, файлы устройства не нужны |
| `vsf.cmd` | запуск из исходников, если Python в PATH |
