# Протокол LAN-сервера Offline Battles (версия 8)

Черновик. Собран по коду клиента `offhangar/network/network_battle.py` (PROTOCOL_VERSION = 8,
CLIENT_BUILD = `1.8.60-native-experimental-20260815`). Сам сервер `lan_battle_server.py` авторы
не выложили, поэтому всё ниже описывает то, что клиент **отправляет** и что он **готов принять**.
Места, которые нужно проверить на живом клиенте, помечены «проверить».

## Транспорт

- TCP, порт по умолчанию **28782**.
- Одно сообщение = один JSON-объект в одну строку, в конце `\n`, кодировка UTF-8.
- Максимальный размер сообщения на клиенте 256 КБ (`MAX_MESSAGE_BYTES`).
- Первое сообщение клиента всегда `hello`. Клиент не шлёт ничего другого, пока не отправит `hello`.
- Поле `type` есть в каждом сообщении. Сообщения без `type` или с незнакомым `type` клиент молча пропускает.
- Клиент сам добавляет к входящим сообщениям поле `_client_received_time`; сервер его не шлёт.

Где включается в клиенте: `res_mods/0.8.2/scripts/client/gui/mods/offhangar/config.json`

```json
"network_mode": true,
"network_server_host": "127.0.0.1",
"network_server_port": 28782,
"nickname": "Player"
```

Вместо `network_mode` можно задать переменную окружения `OFFHANGAR_NETWORK_MODE=1`.
Подключение начинается, когда игрок нажимает «В бой!» в ангаре.

## Фазы

`connecting` (клиент) → `waiting` (лобби/очередь) → `prebattle` (отсчёт) → `battle` → конец боя.

Фаза приходит в `welcome.phase`, `roster.phase` и в `timing.phase` внутри `battle_start` и `snapshot`.

## Ход сессии

```
клиент                         сервер
hello            ─────────▶
                 ◀─────────    welcome          (только этому клиенту)
                 ◀─────────    roster           (всем, при каждом входе/выходе)
start_battle     ─────────▶                     (клиент шлёт сам через queue_wait_time_seconds, 1.5–15 с)
                 ◀─────────    battle_start     (всем)
input (30 Гц)    ─────────▶
                 ◀─────────    snapshot (30 Гц) (всем)
hit_report       ─────────▶
                 ◀─────────    events           (всем)
ping (1 Гц)      ─────────▶
                 ◀─────────    pong
battle_result    ─────────▶                     (только клиент-authority)
                 ◀─────────    events: battle_result
leave            ─────────▶
```

## Клиент → сервер

| type | Поля | Когда |
|---|---|---|
| `hello` | `protocol` (8), `client_build`, `name`, `vehicle` (например `ussr:T-34`), `max_health` | первым сообщением |
| `start_battle` | `map` (необязательно, id карты, например `02_malinovka`) | по таймеру очереди или по кнопке |
| `input` | `forward` и `turn` (−1…1), `aim_yaw`, `gun_pitch`, `fire_seq`; по возможности `x`, `y`, `z`, `yaw`, `reported_health` | не чаще 30 раз в секунду |
| `input` (выстрел) | `fire_seq` (+1 к прошлому), `shell_index` (0–9), `x/y/z`, `yaw`, `aim_yaw`, `gun_pitch` | при выстреле |
| `hit_report` | `target` (id игрока), `shot_seq`, `damage`, `shot_result` (0–2), `shell_index`, `critical`, `x/y/z` точки попадания | клиент попал в другого игрока |
| `ping` | `seq`, `client_time` | раз в секунду |
| `leave` | — | при выходе |
| `bot_manifest` | `bots` (до 30), `manifest_nonce`, `round_id`, `map_frame` | authority сообщает состав ботов |
| `bot_state` | `bots` (до 30) | authority, 30 Гц, позиции ботов |
| `bot_observation` | `contacts` (до 64), `affordances` (до 16), `navigation` | authority, раз в 0.45 с |
| `bot_order_resync` | `revision`, `loaded` | клиент потерял приказы ботов |
| `bot_order_ack` | `revision` | подтверждение приказов ботов |
| `bot_hit_report` | `target` (id бота), `shot_seq`, `damage`, `shot_result`, `critical`, `x/y/z` | игрок попал в бота |
| `bot_human_hit` | `attacker_bot`, `target` (id игрока), `shot_seq`, `damage`, `shot_result`, `critical`, `x/y/z` | бот попал в игрока (шлёт authority) |
| `destructible` | `kind` (tree/column/fragile/…), `chunk_id`, `item_index`, `mat_kind`, `fall_yaw`, `speed`, `x/y/z` | сломан объект карты; только при `sync_destructibles` |
| `rules_state` | `rules.bases["1"/"2"]`: `points` (0–100), `stopped`, `contributors`, `active_contributors`, `invaders`, `cursor` | authority, захват базы |
| `battle_result` | `winner` (0/1/2), `reason`, `base_team` | authority, конец боя |

## Сервер → клиент

### welcome

| Поле | Что значит |
|---|---|
| `player_id` | id игрока на сервере; дальше он в `players[].id`, `target`, `attacker` |
| `name`, `vehicle`, `max_health` | можно вернуть как пришло в `hello` |
| `team` | 1 или 2 |
| `slot` | номер в команде, от 0 |
| `map` | текущая карта |
| `map_pool` | список доступных карт |
| `spawn` | объект, можно `{}` (проверить, что клиент из него читает) |
| `phase` | `waiting` |
| `round_id` | номер боя; клиент отбрасывает snapshot/events с другим `round_id` |
| `bot_authority_id` | `player_id` клиента, который считает ботов, базу и конец боя |

### roster

`players` (список; клиент берёт из записи `vehicle` для экрана очереди), `phase`, `map`, `map_pool`.

### battle_start

`round_id`, `map`, `players`, `bots`, `bot_manifest`, `bot_authority_id`, `delay` (0–5 с),
`timing`, по желанию `bot_orders` + `bot_order_revision`.

### start_denied

`code` (`already_started` клиент игнорирует), `players`.

### snapshot

| Поле | Что значит |
|---|---|
| `round_id` | номер боя |
| `players[]` | `id`, `name`, `vehicle`, `team`, `slot`, `x`, `y`, `z`, `yaw`, `aim_yaw`, `gun_pitch`, `speed`, `turn_velocity`, `pitch`, `roll`, `health`, `max_health`, `alive`, `fire_seq`, `shell_index`, `killer_id`, `killer_kind` (`human`/`bot`), `killer_bot_id`, `world_pose`, `spawn_x`, `spawn_z`, `mobility_disabled`, `mobility_repair_seconds`, `role` |
| `bots[]` | те же поля позы + `nav_source` (`server_baked`/`server_hold`/`client_fallback`), `nav_x/y/z`, `nav_order_revision` |
| `bot_snapshot_mode` | `full` (с позами) или компактный |
| `bot_state_revision` | номер версии состояния ботов |
| `bot_authority_id` | текущий authority |
| `rules` | состояние баз, как в `rules_state` |
| `timing` | см. ниже |
| `bot_orders`, `bot_order_revision` | необязательно |

Запись игрока с `team` не 1 и не 2, с `role: "worker"` или со словом `worker` в имени клиент не рисует.

### events

`events` — список, у каждого события поле `kind`:

| kind | Поля |
|---|---|
| `shot` | `attacker`, `x/y/z`, `aim_yaw`, `gun_pitch`, `shell_index` |
| `hit` | `attacker`, `target`, `damage`, `health` (после попадания), `dead`, `shot_result`, `shell_index`, `x/y/z`, `capture_reset` |
| `health` | `target`, `health`, `dead` |
| `bot_hit` | `attacker`, `target_bot`, `damage`, `health`, `dead`, `shot_result`, `shell_index`, `x/y/z` |
| `bot_human_hit` | `attacker_bot`, `target`, `damage`, `health`, `dead`, `shot_result`, `x/y/z` |
| `destructible` | `destr_kind`, `chunk_id`, `item_index`, `mat_kind`, `fall_yaw`, `speed`, `x/y/z` |
| `authority` | `player_id` |
| `bot_manifest` | `bots` |
| `battle_result` | `winner`, `reason`, `base_team` |

### Остальное

- `bot_manifest_result`: `round_id`, `manifest_nonce`, `accepted`, `bot_ids`, `bots`, `code`.
- `pong`: вернуть `client_time` из `ping`.
- `error`: `message` или `code`, клиент показывает это игроку.

### timing

Все времена относительные, в миллисекундах, поэтому часы на компьютерах синхронизировать не нужно:
`phase` (`prebattle`/`battle`), `start_in_ms` (до начала боя), `remaining_ms` (до конца),
`duration_ms` (по умолчанию 900000 = 15 минут).

## Координаты

Сервер работает в своей системе координат, клиент переводит их на загруженную карту
(`_world_from_server`). Базис строится по точкам респауна команд: ось `z` направлена от базы
команды 1 к базе команды 2, ось `x` вправо от неё.

- `world_pose: true` → `x/z` считаются от точки респауна команды 1 по этому базису.
- `world_pose: false` или поля нет → координаты считаются от собственного места
  в строю (`team`, `slot`, `spawn_x`, `spawn_z`; по умолчанию `spawn_x = slot*12`,
  `spawn_z = -35` для команды 1 и `35` для команды 2).
- Высоту `y` клиент всё равно пересчитывает по земле.
- `yaw`: при `world_pose: false` угол 0 для команды 1 и π для команды 2 означает «лицом к противнику».

Проверить: какие координаты клиент шлёт в `input.x/y/z`: мировые или серверные.
От этого зависит, нужно ли серверу что-то пересчитывать или можно просто пересылать.

## Кто что решает

- Свой танк, попадания по другим и урон считает **клиент**, сервер только раздаёт итог.
- Ботов, захват базы и конец боя считает **клиент-authority** (`bot_authority_id`).
  Даже в бою без ботов кто-то должен быть authority, иначе бой не закончится.
- В оригинальной схеме authority мог быть отдельным скрытым клиентом «SimulationWorker»
  (`OFFHANGAR_WORKER_MODE=authority_worker`), который сервер запускал рядом с собой.
- В коде упоминается, что сервер сам строил маршруты ботов по запечённым графам
  (`nav_source: server_baked`). Для первой версии можно не делать: клиент умеет водить ботов сам (`client_fallback`).

## Открытые вопросы

- [ ] Что клиент читает из `welcome.spawn`.
- [ ] В каком виде клиент шлёт координаты в `input`.
- [ ] Обязателен ли `timing` в `battle_start` для перехода в бой.
- [ ] Какой `bot_authority_id` ставить в бою без ботов (скорее всего, первый игрок).
- [ ] Формат записей `bots` и `bot_manifest` (смотреть `publish_bot_manifest` в `network_battle.py`).
