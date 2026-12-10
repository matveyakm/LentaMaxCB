# Desktop-приложение (Electron + PyInstaller)

Python-бэкенд (Flask + вся логика) упаковывается в один исполняемый файл
PyInstaller, Electron запускает его на свободном порту и показывает в своём окне.
Пользователь не видит ни Python, ни `127.0.0.1`; данные хранятся в
`Application Support` / `AppData` / `~/.local/share`.

## Разработка

```bash
npm install
npm start          # Electron запустит backend из ../.venv/bin/python
```

## Сборка

macOS/Linux:

```bash
./build_backend.sh     # → desktop/backend/lenta-backend
npm run dist:mac       # → desktop/release/*.dmg, *.zip
# или npm run dist:linux
```

Windows:

```bat
build_backend.bat
npm run dist:win
```

Каждый билд собирается **на своей ОС** (PyInstaller не кросс-компилирует).
Для всех трёх платформ удобно использовать GitHub Actions.

## Замечания

- Первый запуск `.dmg`/`.exe` без подписи: macOS — правый клик → «Открыть»;
  Windows — «Подробнее» → «Выполнить всё равно».
- Данные пишутся в app-data, а не в папку приложения.
- `npm run dist:mac` требует установленный Node.js; PyInstaller — Python.
