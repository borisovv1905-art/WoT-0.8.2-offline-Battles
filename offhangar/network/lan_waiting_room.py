# -*- coding: utf-8 -*-
"""Python 2 game thread <-> local Python 3 launcher. No extra network port."""
import io
import json
import os
import re
import time

_active = None
_root = 'offhangar_user'
_request = os.path.join(_root, 'lan-command.json')
_state = os.path.join(_root, 'lan-state.json')
_session = None
_status = ''
_last = 0.0
_hud = []
_hud_failed = False


def _hide_hud():
	while _hud:
		item = _hud.pop()
		try:
			import GUI
			GUI.delRoot(item)
		except Exception:
			pass


def _show_hud(hp, damage, alive):
	global _hud_failed
	if _hud_failed:
		return
	try:
		import GUI
		if not _hud:
			for index in range(3):
				if index < 2:
					item = GUI.Simple('gui/maps/icons/offhangar/internal_debug_pixel.dds')
					item.widthMode = item.heightMode = 'CLIP'
					item.width, item.height = 0.52, 0.012
					item.position = (-0.26, 0.822, 0.08 - index * 0.01)
					item.horizontalAnchor = 'LEFT'
					item.materialFX = 'BLEND'
					item.colour = (25, 26, 29, 220) if not index else (239, 178, 82, 255)
				else:
					item = GUI.Text()
					item.font = 'default_medium.font'
					item.position = (0.0, 0.866, 0.05)
					item.horizontalAnchor = 'CENTER'
					item.colour = (255, 245, 220, 255)
				item.horizontalPositionMode = item.verticalPositionMode = 'CLIP'
				item.verticalAnchor = 'CENTER'
				item.visible = True
				GUI.addRoot(item)
				_hud.append(item)
		_hud[1].width = 0.52 * hp / 15000.0
		_hud[2].text = (u'Белый тигр   %d / 15000 HP     В строю %d     Ваш урон %d' %
			(hp, alive, damage)).encode('utf-8')
	except Exception as error:
		_hide_hud()
		_hud_failed = True
		from gui.mods.offhangar.logging import LOG_ERROR
		LOG_ERROR('White Tiger HUD unavailable: %s' % error)


def is_active():
	return _active is not None


def selected_map():
	return getattr(_active, 'map_name', None)


def _write(data):
	data.update(session=_session, timestamp=time.time())
	try:
		if not os.path.isdir(_root):
			os.makedirs(_root)
		with io.open(_state, 'wb') as stream:
			stream.write(json.dumps(data, ensure_ascii=True).encode('ascii'))
	except IOError:
		pass


def set_status(message):
	global _status
	_status = str(message or '')
	update()


def open(player):
	global _active, _session, _status
	import BigWorld
	_active = player._offhangar_network_client
	_session = str(time.time())
	_status = ''
	client = _active

	last_update = [0.0]

	def poll():
		global _status
		if _active is not client:
			return
		if not client.running or client.phase != 'waiting':
			close()
			if not client.running and client.phase == 'waiting' and getattr(player, 'isInRandomQueue', False):
				player.dequeueRandom()
			return
		if time.time() - last_update[0] >= 2.0:
			update()
			last_update[0] = time.time()
		if os.path.isfile(_request):
			try:
				with io.open(_request, 'rb') as stream:
					cmd = json.loads(stream.read())
				os.remove(_request)
				if cmd.pop('session', None) == _session:
					_status = ''
					if cmd.get('action') == 'start':
						client.request_start()
					elif cmd.get('action') in ('settings', 'ready', 'team', 'transfer', 'move', 'kick'):
						cmd['type'] = 'room'
						client._send(cmd)
			except (IOError, OSError, ValueError, AttributeError, TypeError):
				_status = 'command_error'
		BigWorld.callback(0.2, poll)
	poll()
	return True


def update(player=None):
	if _active is not None:
		data = dict(getattr(_active, 'room', {}))
		data.update(me=_active.player_id, status=_status, host=_active.host,
			latency=getattr(_active, 'room_latency', {}))
		_write(data)


def close():
	global _active
	_hide_hud()
	if _active is not None:
		_write(dict(phase='closed'))
	_active = None


def save_local_result(client, winner):
	message = getattr(client, 'match_progress', None)
	if (not message or client.phase != 'battle' or winner not in (0, 1, 2)
			or message.get('player_id') != client.player_id or message.get('round_id') != client.round_id):
		return
	save_stats(dict(message, winner=winner, source='local'))


def save_stats(message):
	# One file per finished match. Never use a server-provided path.
	key = message.get('match_id', '')
	if not re.match(r'^[0-9a-f]{32}\Z', key):
		return
	folder = os.path.join(_root, 'lan-stats')
	if not os.path.isdir(folder):
		os.makedirs(folder)
	path = os.path.join(folder, key + '.json')
	if os.path.exists(path):
		if message.get('source') == 'local':
			return
		with io.open(path, 'rb') as stream:
			if json.loads(stream.read()).get('source') != 'local':
				return
	record = dict((k, message[k]) for k in (
		'match_id', 'team', 'winner', 'mode', 'map', 'vehicle', 'damage_players',
		'damage_bots', 'kills_players', 'kills_bots', 'shots', 'hits', 'survived'))
	if message.get('source') == 'local':
		record['source'] = 'local'
	if message.get('participants'):
		record['participants'] = message['participants']
		record['player_id'] = message['player_id']
	record['finished'] = int(time.time())
	tmp = path + '.tmp'
	with io.open(tmp, 'wb') as stream:
		stream.write(json.dumps(record, ensure_ascii=True).encode('ascii'))
	if os.path.exists(path) and os.name == 'nt':
		# Python 2 on Windows lacks os.replace. Keep the old record on failure.
		backup = path + '.previous'
		os.rename(path, backup)
		try:
			os.rename(tmp, path)
		except OSError:
			os.rename(backup, path)
			raise
		os.remove(backup)
	else:
		os.rename(tmp, path)


def watch_hangar():
	# Poll on the game thread, without retaining the old avatar or arena.
	global _session
	import BigWorld
	_session = session = str(time.time())
	started = time.time()
	seen = [False]

	def poll():
		if _session != session or _active is not None:
			return
		try:
			from gui import WindowsManager
			from gui.mods.offhangar import offline_battle as flow
			manager = WindowsManager.g_windowsManager
			player = BigWorld.player()
			in_hangar = (getattr(getattr(manager, 'window', None), 'currentInterface', None) == 'hangar'
				and getattr(manager, 'battleWindow', None) is None
				and getattr(player, 'isOffline', False) and flow._network_mode_enabled()
				and not getattr(player, '_offhangar_queue_pending', False)
				and not getattr(player, '_offhangar_network_client', None))
			if in_hangar:
				seen[0] = True
				_write(dict(phase='hangar'))
				if os.path.isfile(_request):
					with io.open(_request, 'rb') as stream:
						cmd = json.loads(stream.read())
					os.remove(_request)
					if (cmd.get('session') == session and cmd.get('action') == 'rejoin'
						and abs(time.time() - float(cmd.get('at', 0))) < 5):
						if flow.start_offline_random_from_hangar(player, 0):
							_write(dict(phase='joining'))
							return
			elif seen[0]:
				_write(dict(phase='closed'))
				seen[0] = False
		except (IOError, OSError, ValueError, AttributeError, TypeError, ImportError):
			pass
		if time.time() - started < 1800:
			BigWorld.callback(1.0, poll)
	BigWorld.callback(2.0, poll)


def battle(client, message):
	global _last
	now = time.time()
	if now - _last < 0.5 and not message.get('battle_result'):
		return
	_last = now
	tiger = message.get('tiger')
	if tiger and getattr(getattr(client.player, 'arena', None), 'period', 0) in (2, 3):
		_show_hud(tiger['hp'], tiger['damage'].get(str(client.player_id), 0),
			sum(1 for p in message['players'] if p['alive']))
	_write(dict(phase='battle', mode=client.mode, me=client.player_id, map=client.map_name,
		players=message.get('players', []), tiger=message.get('tiger'),
		result=message.get('battle_result')))
