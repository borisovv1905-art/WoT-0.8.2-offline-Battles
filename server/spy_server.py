#!/usr/bin/env python3
"""Сервер-шпион для LAN-режима Offline Battles (WoT 0.8.2).

Принимает подключения клиента и записывает каждое сообщение в консоль и в файл
spy_log.jsonl. Нужен, чтобы увидеть, что реально шлёт клиент.

Запуск:
    python spy_server.py              только слушать и записывать
    python spy_server.py --answer     ещё и отвечать welcome/roster, чтобы клиент
                                      дошёл до экрана очереди (экспериментально)

Ключи: --host 0.0.0.0 --port 28782 --log spy_log.jsonl
Нужен только Python 3.8+, без сторонних библиотек.
"""

import argparse
import asyncio
import json
import time

PROTOCOL_VERSION = 8
MAP_POOL = ['02_malinovka', '04_himmelsdorf', '05_prohorovka', '01_karelia']


class Spy:
    def __init__(self, log_path, answer):
        self.log_path = log_path
        self.answer = answer
        self.next_id = 1
        self.clients = {}  # player_id -> (writer, info)
        self.round_id = 1

    def log(self, direction, peer, message):
        record = {
            't': round(time.time(), 3),
            'dir': direction,
            'peer': peer,
            'msg': message,
        }
        line = json.dumps(record, ensure_ascii=False)
        with open(self.log_path, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
        kind = message.get('type') if isinstance(message, dict) else '?'
        # input и ping идут 30 и 1 раз в секунду: в консоль только первые, в файл все
        if kind in ('input', 'ping', 'bot_state') and self._seen(peer, kind) > 3:
            return
        short = json.dumps(message, ensure_ascii=False)
        if len(short) > 300:
            short = short[:300] + '...'
        print('%s %s %s' % ('<-' if direction == 'in' else '->', peer, short), flush=True)

    _counts = {}

    def _seen(self, peer, kind):
        key = (peer, kind)
        self._counts[key] = self._counts.get(key, 0) + 1
        return self._counts[key]

    async def send(self, writer, peer, message):
        writer.write((json.dumps(message, separators=(',', ':')) + '\n').encode('utf-8'))
        await writer.drain()
        self.log('out', peer, message)

    def roster(self):
        players = []
        for pid, (_w, info) in sorted(self.clients.items()):
            players.append({'id': pid, 'name': info['name'], 'vehicle': info['vehicle'],
                            'team': info['team'], 'slot': info['slot']})
        return {'type': 'roster', 'players': players, 'phase': 'waiting',
                'map': MAP_POOL[0], 'map_pool': MAP_POOL}

    async def broadcast_roster(self):
        msg = self.roster()
        for pid, (writer, info) in list(self.clients.items()):
            try:
                await self.send(writer, info['peer'], msg)
            except Exception:
                pass

    async def on_hello(self, writer, peer, msg):
        pid = self.next_id
        self.next_id += 1
        team = 1 if len([1 for _w, i in self.clients.values() if i['team'] == 1]) <= \
            len([1 for _w, i in self.clients.values() if i['team'] == 2]) else 2
        slot = len([1 for _w, i in self.clients.values() if i['team'] == team])
        info = {'peer': peer, 'name': str(msg.get('name') or 'Player'),
                'vehicle': str(msg.get('vehicle') or 'ussr:MS-1'),
                'max_health': int(msg.get('max_health') or 100),
                'team': team, 'slot': slot}
        self.clients[pid] = (writer, info)
        authority = min(self.clients)
        await self.send(writer, peer, {
            'type': 'welcome', 'player_id': pid, 'name': info['name'],
            'vehicle': info['vehicle'], 'max_health': info['max_health'],
            'team': team, 'slot': slot, 'map': MAP_POOL[0], 'map_pool': MAP_POOL,
            'spawn': {}, 'phase': 'waiting', 'round_id': self.round_id,
            'bot_authority_id': authority,
        })
        await self.broadcast_roster()
        return pid

    async def handle(self, reader, writer):
        addr = writer.get_extra_info('peername')
        peer = '%s:%s' % (addr[0], addr[1]) if addr else '?'
        print('== подключился %s' % peer, flush=True)
        pid = None
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                text = line.decode('utf-8', 'replace').strip()
                if not text:
                    continue
                try:
                    msg = json.loads(text)
                except ValueError:
                    self.log('in', peer, {'_raw': text[:2000]})
                    continue
                self.log('in', peer, msg)
                if not self.answer or not isinstance(msg, dict):
                    continue
                kind = msg.get('type')
                if kind == 'hello' and pid is None:
                    if msg.get('protocol') != PROTOCOL_VERSION:
                        print('!! протокол клиента %r, ожидался %r' % (
                            msg.get('protocol'), PROTOCOL_VERSION), flush=True)
                    pid = await self.on_hello(writer, peer, msg)
                elif kind == 'ping':
                    await self.send(writer, peer, {'type': 'pong', 'seq': msg.get('seq'),
                                                   'client_time': msg.get('client_time')})
                elif kind == 'start_battle':
                    # бой пока не запускаем: этап 3
                    await self.send(writer, peer, {'type': 'start_denied',
                                                   'code': 'spy_server_has_no_battles',
                                                   'players': len(self.clients)})
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            print('== отключился %s' % peer, flush=True)
            if pid is not None:
                self.clients.pop(pid, None)
                await self.broadcast_roster()
            writer.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=28782)
    parser.add_argument('--log', default='spy_log.jsonl')
    parser.add_argument('--answer', action='store_true',
                        help='отвечать welcome/roster/pong')
    args = parser.parse_args()
    spy = Spy(args.log, args.answer)
    server = await asyncio.start_server(spy.handle, args.host, args.port)
    print('Шпион слушает %s:%d, лог: %s, режим: %s' % (
        args.host, args.port, args.log, 'с ответами' if args.answer else 'только запись'),
        flush=True)
    async with server:
        await server.serve_forever()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print('Остановлен.')
