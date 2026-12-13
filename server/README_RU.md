# LAN-сервер для Offline Battles 0.8.2

Сервер взят из проекта [pengw0048/wot-offline-battles](https://github.com/pengw0048/wot-offline-battles),
ветка `release/0.8.2-v1.8.59`, лицензия GPLv3. Из этой ветки и вырос мод fr3asikx, протокол
у них один и тот же (версия 8).

## Что изменено относительно оригинала

- `CLIENT_BUILD` в `lan_battle_server.py`: `1.8.59` заменено на `1.8.60-native-experimental-20260815`.
  Сервер пускает только клиентов с точно такой же сборкой, а мод fr3asikx называет себя 1.8.60.
- `server_bot_ai.py` и `server_bot_navigation.py` берут `bot_ai_cover.py`, `bot_ai_navigation.py`
  и навигационные графы из папки `offhangar/` этого репозитория. У fr3asikx графы и стартовые
  позиции перепечены, и серверу нужны те же данные, что и клиенту.

Сервер должен лежать в папке `server/` рядом с папкой `offhangar/`.

## Запуск

Нужен Python 3. Двойной щелчок по `RUN_SERVER.bat` или:

```
python lan_battle_server.py --host 0.0.0.0 --port 28782
```

Если друзья подключаются с других компьютеров, разрешите входящий TCP 28782 в брандмауэре.

## Клиент

В `res_mods/0.8.2/scripts/client/gui/mods/offhangar/config.json` у каждого игрока:

```json
"network_mode": true,
"network_server_host": "адрес сервера",
"network_server_port": 28782
```

Подробности в `LAN_SERVER.md` (оригинальная инструкция автора, на английском).

## Остальные файлы

- `spy_server.py`: сервер-шпион для отладки, записывает всё, что шлёт клиент.
- `PROTOCOL.md`: описание протокола, собранное по коду клиента.
