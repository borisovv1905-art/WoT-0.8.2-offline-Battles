#!/usr/bin/env python3
"""Ставит мод из этого репозитория в установленный клиент WoT 0.8.2.

Раскладка как в релизе Offline_Battles_2.0_res_mods.zip:

    репозиторий               ->  <игра>/res_mods/0.8.2/scripts/client/
    offhangar/...             ->  gui/mods/offhangar/...  и  offhangar/...
    gui/...                   ->  gui/...

Что скрипт НЕ трогает:
- config_defaults.json и config.json в папке игры (там ваши настройки,
  например network_mode; мод читает config_defaults.json);
  чтобы заменить его версией из репозитория, есть ключ --overwrite-config;
- CameraNode.pyc и OfflineEntity.pyc: это загрузчик мода, без них мод не стартует;
- файлы, которых нет в репозитории (navmesh, tools и т. п. из релиза).

Рядом с каждым скопированным .py удаляется старый .pyc: загрузчик 0.8.2 берёт
байткод раньше исходника, и старый .pyc незаметно спрятал бы новый код.

Примеры:
    python tools/deploy.py "D:/Games/WoT082"            установить
    python tools/deploy.py "D:/Games/WoT082" --dry-run  только показать, что изменится
    python tools/deploy.py --network 127.0.0.1           включить LAN-режим
    python tools/deploy.py --offline                     выключить LAN-режим

Путь к игре запоминается в tools/deploy_target.txt (файл в .gitignore),
дальше его можно не указывать.
"""

import argparse
import json
import os
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET_FILE = os.path.join(REPO, 'tools', 'deploy_target.txt')
CLIENT_SUBDIR = os.path.join('res_mods', '0.8.2', 'scripts', 'client')

SKIP_DIRS = {'.git', '__pycache__', 'offhangar_user'}
SKIP_SUFFIXES = ('.md', '.bak', '.pyc', '.pyo', '.orig', '.tmp')
SKIP_NAME_PARTS = ('.bak_',)
PROTECTED = {'CameraNode.pyc', 'OfflineEntity.pyc'}
CONFIG_NAME = 'config.json'
# Мод читает настройки из config_defaults.json; config.json нужен, только если его нет.
CONFIG_NAMES = ('config_defaults.json', 'config.json')


def read_target(arg):
    if arg:
        return os.path.abspath(arg)
    if os.path.isfile(TARGET_FILE):
        with open(TARGET_FILE, encoding='utf-8') as f:
            value = f.read().strip()
        if value:
            return value
    sys.exit('Укажите путь к папке игры, например: python tools/deploy.py "D:/Games/WoT082"')


def check_game(game):
    if not os.path.isfile(os.path.join(game, 'WorldOfTanks.exe')):
        sys.exit('В папке %s нет WorldOfTanks.exe. Это точно папка игры?' % game)
    client = os.path.join(game, CLIENT_SUBDIR)
    if not os.path.isdir(os.path.join(client, 'gui', 'mods')):
        sys.exit('Не найдено %s\\gui\\mods. Сначала распакуйте релиз '
                 'Offline_Battles_2.0_res_mods.zip в папку игры.' % client)
    return client


def wanted(name):
    if name.endswith(SKIP_SUFFIXES):
        return False
    return not any(part in name for part in SKIP_NAME_PARTS)


def walk(src_dir):
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if wanted(name):
                path = os.path.join(root, name)
                yield os.path.relpath(path, src_dir)


def plan(client):
    """Список (откуда, куда) для всех файлов мода."""
    pairs = []
    offhangar = os.path.join(REPO, 'offhangar')
    for rel in walk(offhangar):
        src = os.path.join(offhangar, rel)
        for base in (os.path.join(client, 'gui', 'mods', 'offhangar'),
                     os.path.join(client, 'offhangar')):
            pairs.append((src, os.path.join(base, rel)))
    gui = os.path.join(REPO, 'gui')
    for rel in walk(gui):
        pairs.append((os.path.join(gui, rel), os.path.join(client, 'gui', rel)))
    return pairs


def same_content(a, b):
    if not os.path.isfile(b) or os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, 'rb') as fa, open(b, 'rb') as fb:
        return fa.read() == fb.read()


def deploy(client, dry_run, overwrite_config):
    copied = skipped_same = kept_config = removed_pyc = 0
    for src, dst in plan(client):
        name = os.path.basename(dst)
        if name in CONFIG_NAMES and os.path.isfile(dst) and not overwrite_config:
            kept_config += 1
            continue
        if same_content(src, dst):
            skipped_same += 1
        else:
            print('  копирую', os.path.relpath(dst, client))
            if not dry_run:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
            copied += 1
        if dst.endswith('.py'):
            pyc = dst + 'c'
            if os.path.basename(pyc) not in PROTECTED and os.path.isfile(pyc):
                print('  удаляю старый', os.path.relpath(pyc, client))
                if not dry_run:
                    os.remove(pyc)
                removed_pyc += 1
    print('Готово%s: скопировано %d, без изменений %d, удалено .pyc %d, '
          'config.json оставлен как был: %d' % (
              ' (пробный прогон, ничего не записано)' if dry_run else '',
              copied, skipped_same, removed_pyc, kept_config))


def set_network(client, enabled, host_port, dry_run):
    host, port = None, None
    if host_port:
        host, _, port_text = host_port.partition(':')
        port = int(port_text) if port_text else 28782
    paths = []
    for base in (os.path.join(client, 'gui', 'mods', 'offhangar'),
                 os.path.join(client, 'offhangar')):
        for config_name in CONFIG_NAMES:
            path = os.path.join(base, config_name)
            if os.path.isfile(path):
                paths.append(path)
    for path in paths:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        data['network_mode'] = bool(enabled)
        if host:
            data['network_server_host'] = host
            data['network_server_port'] = port
        print('  %s: network_mode=%s, сервер %s:%s' % (
            os.path.relpath(path, client), data['network_mode'],
            data.get('network_server_host'), data.get('network_server_port')))
        if not dry_run:
            with open(path, 'w', encoding='utf-8', newline='\n') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.write('\n')


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('game', nargs='?', help='папка игры, где лежит WorldOfTanks.exe')
    parser.add_argument('--dry-run', action='store_true', help='ничего не записывать')
    parser.add_argument('--overwrite-config', action='store_true',
                        help='заменить config.json в игре версией из репозитория')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--network', metavar='HOST[:PORT]',
                       help='включить LAN-режим с этим сервером (только настройки)')
    group.add_argument('--offline', action='store_true',
                       help='выключить LAN-режим (только настройки)')
    args = parser.parse_args()

    game = read_target(args.game)
    client = check_game(game)
    if args.game and not args.dry_run:
        with open(TARGET_FILE, 'w', encoding='utf-8') as f:
            f.write(game + '\n')
    print('Игра:', game)

    if args.network or args.offline:
        set_network(client, bool(args.network), args.network, args.dry_run)
        return
    deploy(client, args.dry_run, args.overwrite_config)


if __name__ == '__main__':
    main()
