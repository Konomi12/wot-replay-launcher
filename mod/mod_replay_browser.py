# -*- coding: utf-8 -*-
"""Replay browser for World of Tanks: a list of replays with tank pictures,
date and map, opened from the login screen or the garage. Clicking an entry
plays it in the running client. While a replay plays, a panel with a timeline
offers seeking, playback speeds and the game's cameras, including free flight."""
import json
import os
import struct
import time

import BigWorld
import GUI
import Keys
import ResMgr
import WGC
import ArenaType
import BattleReplay
import ReplayEvents
from aih_constants import CTRL_MODE_NAME
from Avatar import PlayerAvatar
from BattleFeedbackCommon import BATTLE_EVENT_TYPE
from constants import ARENA_PERIOD
from Event import Event
import game
import nations
from debug_utils import LOG_CURRENT_EXCEPTION, LOG_NOTE
from gui import GUI_CTRL_MODE_FLAG
from helpers import dependency, getClientLanguage
from items import vehicles
from frameworks.wulf import WindowLayer
from gui.app_loader import observers
from gui.Scaleform.daapi.view.login.login_modes import base_wgc_mode
from gui.battle_control.controllers.feedback_events import PlayerFeedbackEvent
from skeletons.gameplay import GameplayStateID, IGameplayLogic
from skeletons.connection_mgr import IConnectionManager
from skeletons.gui.app_loader import IAppLoader
from skeletons.gui.login_manager import ILoginManager

VERSION = '1.1.1'
FLY_KEYS = (Keys.KEY_W, Keys.KEY_A, Keys.KEY_S, Keys.KEY_D, Keys.KEY_Q, Keys.KEY_E, Keys.KEY_I, Keys.KEY_K)
REPLAYS = 'replays'
CONFIG = os.path.join('mods', 'configs', 'replay_browser.json')
NEXT = os.path.join('mods', 'configs', 'replay_browser_next.json')
NEXT_VALID = 600  # seconds
HITS = os.path.join('mods', 'configs', 'replay_browser_hits')
RES = 'gui/replay_browser/'
SPACE = observers.GuiGlobalSpaceID
S = GUI.Simple

DEPTH = 0.1  # everything here has to be nearer than the game's own interface

WHITE = (240, 237, 226, 255)
GREY = (168, 166, 154, 255)
GOLD = (240, 186, 92, 255)
DARK = (28, 24, 14, 255)
RED = (236, 120, 92, 255)

PL = {
    'title': u'Powtórki', 'close': u'Zamknij', 'button': u'Powtórki', 'prev': u'Wstecz', 'next': u'Dalej',
    'page': u'Strona %d z %d', 'count': u'%d w folderze replays',
    'empty': u'W folderze replays nie ma żadnych powtórek.',
    'broken': u'Nie da się odczytać tego pliku',
    'other': u'Inna wersja gry: %s',
    'ask_version': u'Ta powtórka jest z wersji %s i może się nie odtworzyć. Kliknij ją jeszcze raz, żeby spróbować.',
    'ask_garage': u'Gra uruchomi się ponownie i puści powtórkę. Kliknij ją jeszcze raz, żeby zacząć.',
    'ask_both': u'Gra uruchomi się ponownie. Powtórka jest z wersji %s i może się nie odtworzyć. Kliknij jeszcze raz.',
    'busy': u'Najpierw wyjdź z kolejki do bitwy.',
    'failed': u'Gra nie otworzyła tej powtórki.',
    'leaving': u'Uruchamiam grę ponownie…',
    'begin': u'Od nowa', 'battle': u'Start bitwy', 'pause': u'Pauza', 'resume': u'Odtwarzaj',
    'hit_prev': u'Poprzednie trafienie', 'hit_next': u'Następne trafienie',
    'speed': u'Tempo', 'camera': u'Kamera', 'cam_saved': u'Z nagrania', 'cam_tank': u'Wokół czołgu',
    'cam_fly': u'Wolny lot', 'hide': u'Ukryj', 'seeking': u'Przewijam…', 'scanning': u'Szukam trafień w tej powtórce…',
    'fly_hint': u'WSAD lot, Q i E w górę i w dół, I i K szybciej i wolniej, obrót z prawym przyciskiem myszy',
    'panel_hint': u'%s ukrywa panel i oddaje mysz kamerze',
}
EN = {
    'title': u'Replays', 'close': u'Close', 'button': u'Replays', 'prev': u'Back', 'next': u'Next',
    'page': u'Page %d of %d', 'count': u'%d in the replays folder',
    'empty': u'There are no replays in the replays folder.',
    'broken': u'This file cannot be read',
    'other': u'Different game version: %s',
    'ask_version': u'This replay is from version %s and may not play. Click it again to try.',
    'ask_garage': u'The game will restart and play the replay. Click it again to start.',
    'ask_both': u'The game will restart. The replay is from version %s and may not play. Click again.',
    'busy': u'Leave the battle queue first.',
    'failed': u'The game did not open this replay.',
    'leaving': u'Restarting the game…',
    'begin': u'Restart', 'battle': u'Battle start', 'pause': u'Pause', 'resume': u'Play',
    'hit_prev': u'Previous hit', 'hit_next': u'Next hit',
    'speed': u'Speed', 'camera': u'Camera', 'cam_saved': u'Recorded', 'cam_tank': u'Around the tank',
    'cam_fly': u'Free flight', 'hide': u'Hide', 'seeking': u'Seeking…', 'scanning': u'Looking for hits in this replay…',
    'fly_hint': u'WASD fly, Q and E up and down, I and K faster and slower, hold the right mouse button to look',
    'panel_hint': u'%s hides the panel and gives the mouse to the camera',
}
DEFAULTS = {'hotkey': 'KEY_F9', 'login_button': True, 'replay_panel': True,
            'replay_panel_bottom': 58, 'scan_hits': True, 'garage_button': True, 'garage_button_position': [0.0, 0.62]}


def guarded(func):
    """A mistake in this mod must never break the game's own code."""
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception:
            LOG_CURRENT_EXCEPTION()
    return wrapper


def loadConfig():
    cfg = dict(DEFAULTS)
    try:
        if os.path.isfile(CONFIG):
            with open(CONFIG, 'rb') as f:
                stored = json.loads(f.read())
            cfg.update((k, v) for k, v in stored.iteritems() if k in DEFAULTS)
        else:
            if not os.path.isdir(os.path.dirname(CONFIG)):
                os.makedirs(os.path.dirname(CONFIG))
            with open(CONFIG, 'wb') as f:
                f.write(json.dumps(DEFAULTS, indent=4, sort_keys=True))
    except Exception:
        LOG_CURRENT_EXCEPTION()
    return cfg


class Fonts(object):
    """Text drawn with this mod's own fonts, see tools/make_assets.py."""

    def __init__(self):
        data = json.loads(ResMgr.openSection(RES + 'fonts.json').asBinary)
        self.__glyphs = {u' ': (0, 32)}
        for page, chars in enumerate(data['pages']):
            for i, char in enumerate(chars):
                self.__glyphs[char] = (page, 33 + i)
        self.__sizes = dict((int(k), v) for k, v in data['sizes'].iteritems())

    def pick(self, wanted):
        return min(self.__sizes, key=lambda size: abs(size - wanted))

    def height(self, size):
        return self.__sizes[size][0]['h']

    def runs(self, text, size):
        import unicodedata
        result = []
        for char in text:
            glyph = self.__glyphs.get(char)
            if glyph is None:
                glyph = self.__glyphs.get(unicodedata.normalize('NFKD', char)[0], (0, ord('?')))
            page, code = glyph
            if result and (result[-1][0] == page or char == u' '):
                last = result[-1]
            else:
                last = [page, '', 0]
                result.append(last)
            last[1] += chr(code)
            last[2] += self.__sizes[size][last[0]]['w'][code - 32]
        return result

    def width(self, text, size):
        return sum(run[2] for run in self.runs(text, size))

    def fit(self, text, size, width):
        if self.width(text, size) <= width:
            return text
        while text and self.width(text + u'…', size) > width:
            text = text[:-1]
        return text.rstrip() + u'…'


class Layer(object):
    """A group of native GUI components that can be removed together."""

    def __init__(self, fonts):
        self.__items = []
        self.__fonts = fonts

    def clear(self):
        for item in self.__items:
            GUI.delRoot(item)
        self.__items = []

    def __place(self, item, x, y, z):
        item.horizontalPositionMode = item.verticalPositionMode = S.ePositionMode.PIXEL
        item.horizontalAnchor = S.eHAnchor.LEFT
        item.verticalAnchor = S.eVAnchor.TOP
        item.widthMode = item.heightMode = S.eSizeMode.PIXEL
        item.position = (int(x), int(y), z * DEPTH)
        GUI.addRoot(item)
        self.__items.append(item)

    def image(self, texture, x, y, w, h, z):
        item = GUI.Simple(texture)
        item.materialFX = S.eMaterialFX.BLEND
        item.filterType = S.eFilterType.LINEAR
        item.widthMode = item.heightMode = S.eSizeMode.PIXEL
        item.size = (int(w), int(h))
        self.__place(item, x, y, z)
        return item

    def text(self, text, x, y, size, colour, z):
        for page, chars, width in self.__fonts.runs(text, size):
            item = GUI.Text(chars)
            item.font = 'replay_browser_f%d_%d.font' % (size, page)
            item.colour = colour
            self.__place(item, x, y, z)
            x += width


def cursorPixels():
    x, y = GUI.mcursor().position
    w, h = GUI.screenResolution()
    return (x + 1.0) * w / 2.0, (1.0 - y) * h / 2.0


def cursorInside(rect):
    cx, cy = cursorPixels()
    x, y, w, h = rect
    return x <= cx < x + w and y <= cy < y + h


def frame(layer, rect, t):
    x, y, w, h = rect
    for bx, by, bw, bh in ((x, y, w, t), (x, y + h - t, w, t), (x, y, t, h), (x + w - t, y, t, h)):
        layer.image(RES + 'hover.png', bx, by, bw, bh, 0.3)


class Replays(object):
    """Files in the replays folder, newest first. Headers are read on demand."""

    def __init__(self):
        self.names = []
        self.__cache = {}
        self.__maps = {}
        for arena in ArenaType.g_cache.itervalues():
            self.__maps.setdefault(arena.geometryName, arena.name)
        self.version = str(BigWorld.wg_getProductVersion()).strip()

    def scan(self):
        found = []
        if os.path.isdir(REPLAYS):
            for name in os.listdir(REPLAYS):
                if name.lower().endswith('.wotreplay'):
                    try:
                        st = os.stat(os.path.join(REPLAYS, name))
                    except OSError:
                        continue
                    if st.st_size:
                        found.append((self.__played(name, st.st_mtime), name, st.st_size))
        found.sort(reverse=True)
        self.names = found

    @staticmethod
    def __played(name, modified):
        # the game names replays 20261228_2309_...; copies of files keep that but not their time
        stamp = name[:8] + name[9:13]
        if len(stamp) == 12 and stamp.isdigit() and name[8] == '_':
            return stamp
        return time.strftime('%Y%m%d%H%M', time.localtime(modified))

    def info(self, index):
        key = self.names[index]
        if key not in self.__cache:
            self.__cache[key] = self.__read(key[1])
        return self.__cache[key]

    def __read(self, name):
        info = {'file': name, 'ok': False, 'tank': None, 'map': None, 'date': u'', 'picture': None, 'mapPicture': None,
                'version': u'', 'other': False}
        try:
            with open(os.path.join(REPLAYS, name), 'rb') as f:
                magic, blocks, size = struct.unpack('<III', f.read(12))
                if magic != 0x11343212 or not 0 < size < 8 << 20:
                    return info
                meta = json.loads(f.read(size))
            info['ok'] = True
            info['date'] = meta.get('dateTime', u'')[:16]
            info['version'] = meta.get('clientVersionFromExe', u'').replace(',', '.').replace(' ', '')
            info['other'] = info['version'] != self.version
            geometry = str(meta.get('mapName', ''))
            info['map'] = self.__text(self.__maps.get(geometry)) or meta.get('mapDisplayName') or geometry.decode('utf-8')
            nation, _, tank = str(meta.get('playerVehicle', '')).partition('-')
            info['tank'] = self.__tankName(nation, tank) or tank.decode('utf-8')
            info['picture'] = self.__existing('gui/maps/shop/vehicles/360x270/%s.png' % tank)
            info['mapPicture'] = self.__existing('gui/maps/icons/map/small/%s.png' % geometry)
        except Exception:
            LOG_NOTE('[replay_browser] cannot read', name)
        return info

    @staticmethod
    def __text(value):
        return value.decode('utf-8') if isinstance(value, str) else value

    @staticmethod
    def __existing(path):
        return path if ResMgr.isFile(path) else None

    def __tankName(self, nation, tank):
        try:
            nationID, tankID = vehicles.g_list.getIDsByName('%s:%s' % (nation, tank))
            return self.__text(vehicles.g_list.getList(nationID)[tankID].userString)
        except Exception:
            return None


class Player(object):
    """Plays a replay in the running client and brings the login screen back.

    The normal client only knows how to finish a replay that was started from
    the command line (it quits), so the interface is handed to the game's own
    replay tracker for that time and the login state is requested afterwards."""

    gameplay = dependency.descriptor(IGameplayLogic)
    appLoader = dependency.descriptor(IAppLoader)

    def __init__(self, onFinished):
        self.active = False
        self.__onFinished = onFinished
        self.__undo = []
        self.__known = None

    def play(self, name):
        ctrl = BattleReplay.g_replayCtrl
        try:
            self.__dropLeftovers()
            self.__begin(ctrl)
            started = ctrl.play('./%s/%s' % (REPLAYS, name))
        except Exception:
            LOG_CURRENT_EXCEPTION()
            started = False
        LOG_NOTE('[replay_browser] play', name, started)
        if not started:
            self.__end()
        return started

    def __dropLeftovers(self):
        """The game expects to quit after a replay and leaves parts of the closed battle interface
        listening. They fail in the next replay, and every attempt to seek fails with them."""
        events = [(name, event) for name, event in vars(ReplayEvents.g_replayEvents).items() if isinstance(event, Event)]
        if self.__known is None:
            self.__known = dict((name, list(event)) for name, event in events)
            return
        for name, event in events:
            for listener in list(event):
                if listener not in self.__known.get(name, ()):
                    event -= listener

    def __begin(self, ctrl):
        self.active = True
        owner = self.appLoader._AppLoader__observer
        proxy = owner._GameplayStatesObserver__proxy
        tracker = owner._GameplayStatesObserver__tracker
        replacement = [observers.ReplayAppTracker(proxy),
                       observers.CreateLobbyObserver(GameplayStateID.OFFLINE, proxy),
                       observers.LoginObserver(GameplayStateID.LOGIN, proxy)]
        self.gameplay.removeStateObserver(tracker)
        self.__undo.append(lambda: self.gameplay.addStateObserver(tracker))
        for item in replacement:
            self.gameplay.addStateObserver(item)
            self.__undo.append(lambda item=item: self.gameplay.removeStateObserver(item))

        stop = ctrl.stop

        def stopAndReturn(*args, **kwargs):
            result = stop(*args, **kwargs)
            self.__finish(kwargs.get('isDestroyed', args[2] if len(args) > 2 else False))
            return result

        ctrl.stop = stopAndReturn
        self.__undo.append(lambda: ctrl.__dict__.pop('stop', None))

        # The question about another game version belongs to the command line
        # start and would never show up here; the list has already asked.
        cls = type(ctrl)
        enabled = cls.__dict__['scriptModalWindowsEnabled']
        cls.scriptModalWindowsEnabled = property(
            lambda ctrl: BigWorld.player() is not None and enabled.__get__(ctrl, cls))
        self.__undo.append(lambda: setattr(cls, 'scriptModalWindowsEnabled', enabled))

    def __end(self):
        self.active = False
        while self.__undo:
            try:
                self.__undo.pop()()
            except Exception:
                LOG_CURRENT_EXCEPTION()

    @guarded
    def __finish(self, isDestroyed):
        if not self.active:
            return
        if isDestroyed:
            self.__end()
            return
        self.gameplay.goToLoginByRQ()
        self.__end()
        LOG_NOTE('[replay_browser] finished')
        self.__onFinished()


class Hits(object):
    """Damage dealt and received and the player's kills, with their time in the
    replay. Collected from the events the game replays, also while it seeks, and
    kept in a small file once the whole replay has been seen."""

    def __init__(self, path):
        self.battleStart = None
        self.damage = []  # (seconds, dealt by the player, amount)
        self.kills = []
        self.complete = False
        self.version = 0
        self.__known = set()
        self.__file = os.path.join(HITS, '%s_%d.json' % (os.path.basename(path), os.path.getsize(path)))
        if os.path.isfile(self.__file):
            try:
                with open(self.__file, 'rb') as f:
                    data = json.loads(f.read())
                self.damage = [(float(t), bool(dealt), int(amount)) for t, dealt, amount in data['damage']]
                self.kills = [float(t) for t in data['kills']]
                self.battleStart = data['battleStart']
                self.complete = True
            except Exception:
                LOG_CURRENT_EXCEPTION()

    def add(self, now, events):
        if self.complete:
            return
        for data in events:
            event = PlayerFeedbackEvent.fromDict(data, None)
            if event is None:
                continue
            kind = event.getBattleEventType()
            if kind not in (BATTLE_EVENT_TYPE.DAMAGE, BATTLE_EVENT_TYPE.RECEIVED_DAMAGE, BATTLE_EVENT_TYPE.KILL):
                continue
            amount = 0 if kind == BATTLE_EVENT_TYPE.KILL else int(event.getExtra().getDamage())
            # going back and watching again repeats the same events
            key = (round(now), kind, event.getTargetID(), amount)
            if key in self.__known or (key[0] - 1,) + key[1:] in self.__known or (key[0] + 1,) + key[1:] in self.__known:
                continue
            self.__known.add(key)
            if kind == BATTLE_EVENT_TYPE.KILL:
                self.kills.append(now)
            elif amount > 0:
                self.damage.append((now, kind == BATTLE_EVENT_TYPE.DAMAGE, amount))
            self.version += 1

    def finish(self):
        if self.complete:
            return
        self.complete = True
        self.version += 1
        self.damage.sort()
        self.kills.sort()
        try:
            if not os.path.isdir(HITS):
                os.makedirs(HITS)
            with open(self.__file, 'wb') as f:
                f.write(json.dumps({'damage': self.damage, 'kills': self.kills, 'battleStart': self.battleStart}))
        except Exception:
            LOG_CURRENT_EXCEPTION()

    def moments(self):
        return sorted([hit[0] for hit in self.damage] + self.kills)


class ReplayPanel(object):
    """Timeline, speeds and cameras for the replay being watched. Works only
    while the client plays a replay file, never in a battle."""

    appLoader = dependency.descriptor(IAppLoader)
    SPEEDS = (0.0625, 0.125, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0)

    def __init__(self, cfg, key, tr):
        self.__cfg, self.__key, self.__tr = cfg, key, tr
        self.__keyName = str(cfg['hotkey']).replace('KEY_', '')
        self.__fonts = None
        self.__static = self.__dynamic = self.__marker = self.__tip = None
        self.__fill = None
        self.__detachEvents = lambda: None
        self.__reset()
        events = ReplayEvents.g_replayEvents
        events.onTimeWarpFinish += self.__onSeekFinished
        playing = events.onPlaying

        def onPlaying():
            playing()
            self.__onPlaying()

        events.onPlaying = onPlaying

    def __reset(self):
        self.__detachEvents()
        self.__attached = False
        self.__open = self.__cfg['replay_panel']
        self.__drawn = None
        self.__shown = None
        self.__hover = None
        self.__areas = []
        self.__track = None
        self.__drag = False
        self.__looking = False
        self.__hits = None
        self.__scan = None
        self.__scanFailed = False
        self.__rect = None

    # -- life cycle

    @guarded
    def __onPlaying(self):
        ctrl = BattleReplay.g_replayCtrl
        if ctrl.isServerSideReplay:
            return
        self.__clear()
        self.__reset()
        self.__attached = True
        native = ctrl._BattleReplay__replayCtrl
        original = ctrl.onPostTickCallback

        def tick():
            original()
            self.__update()

        native.postTickCallback = tick
        self.__hits = hits = Hits(ctrl._BattleReplay__fileName)
        nativeEvents = PlayerAvatar.__dict__['onBattleEvents']

        def onBattleEvents(avatar, events):
            try:
                hits.add(self.__now(), events)
            except Exception:
                LOG_CURRENT_EXCEPTION()
            return nativeEvents(avatar, events)

        PlayerAvatar.onBattleEvents = onBattleEvents
        
        def detachEvents():
            PlayerAvatar.onBattleEvents = nativeEvents
            self.__detachEvents = lambda: None

        self.__detachEvents = detachEvents

    @guarded
    def detach(self):
        """The replay is over. Going back also ends it inside the game, but that is not the end for the panel."""
        ctrl = BattleReplay.g_replayCtrl
        ctrl._BattleReplay__replayCtrl.postTickCallback = ctrl.onPostTickCallback
        self.__clear()
        self.__reset()

    @guarded
    def __onSeekFinished(self, *_):
        self.__drawn = None
        if self.__scan is not None and self.__scan[0] == 'forward' and self.__attached:
            self.__hits.finish()
            self.__scan = ('back', self.__scan[1])
            BigWorld.callback(0.0, self.__scanBack)
        else:
            self.__scan = None

    @guarded
    def __scanBack(self):
        if self.__attached and self.__scan is not None:
            self.__seek(self.__scan[1])

    def __startScan(self):
        self.__scan = ('forward', self.__now())
        try:
            self.__seek(self.__length() - 1.0)
        except Exception:
            # not worth disturbing the replay: hits will show up while it plays
            LOG_CURRENT_EXCEPTION()
            self.__scan = None
            self.__scanFailed = True

    def __clear(self):
        self.__fill = None
        for layer in (self.__static, self.__dynamic, self.__marker, self.__tip):
            if layer is not None:
                layer.clear()

    def __ready(self):
        ctrl = BattleReplay.g_replayCtrl
        return (self.__attached and ctrl.isPlaying and ctrl.isClientReady and
                self.appLoader.getSpaceID() == SPACE.BATTLE and getattr(BigWorld.player(), 'inputHandler', None) is not None)

    def __battlePageReady(self):
        """Seeking updates the battle interface, so on a slow start it has to wait until that is loaded."""
        app = self.appLoader.getDefBattleApp()
        container = app.containerManager.getContainer(WindowLayer.VIEW) if app and app.containerManager else None
        page = container.getView() if container else None
        if page is None or getattr(page, '_isBattleLoading', False):
            return False
        panel = page.components.get('damagePanel')
        return panel is None or panel.flashObject is not None

    # -- state of the replay

    @staticmethod
    def __now():
        return max(0.0, BattleReplay.g_replayCtrl._BattleReplay__replayCtrl.getTimeMark(
            BattleReplay.REPLAY_TIME_MARK_CURRENT_TIME))

    @staticmethod
    def __length():
        return max(1.0, BattleReplay.g_replayCtrl._BattleReplay__replayCtrl.getTimeMark(
            BattleReplay.REPLAY_TIME_MARK_REPLAY_FINISHED))

    def __findBattleStart(self):
        arena = getattr(BigWorld.player(), 'arena', None)
        if self.__hits.battleStart is not None or arena is None:
            return
        left = arena.periodEndTime - BigWorld.serverTime()
        if arena.period == ARENA_PERIOD.PREBATTLE:
            start = self.__now() + left
        elif arena.period == ARENA_PERIOD.BATTLE:
            start = self.__now() - (arena.periodLength - left)
        else:
            return
        if 0.0 <= start < self.__length():
            self.__hits.battleStart = start

    @staticmethod
    def __camera():
        if BigWorld.player().inputHandler.ctrlModeName == CTRL_MODE_NAME.VIDEO:
            return 'fly'
        return 'saved' if BattleReplay.g_replayCtrl.isControllingCamera else 'tank'

    # -- actions

    def __seek(self, seconds):
        ctrl = BattleReplay.g_replayCtrl
        if ctrl.isTimeWarpInProgress:
            return
        seconds = max(0.0, min(self.__length() - 0.5, seconds))
        if seconds < self.__now():
            ctrl._BattleReplay__aoi.reset()
        ctrl.timeWarp(seconds)
        self.__drawn = None

    def __seekHit(self, forward):
        # stop a few seconds early, so that the shot itself is visible
        moments = [max(0.0, moment - 3.0) for moment in self.__hits.moments()]
        now = self.__now()
        if forward:
            moments = [m for m in moments if m > now + 1.0]
            if moments:
                self.__seek(moments[0])
        else:
            moments = [m for m in moments if m < now - 2.0]
            if moments:
                self.__seek(moments[-1])

    def __setSpeed(self, speed):
        ctrl = BattleReplay.g_replayCtrl
        if not ctrl.isFinished():
            ctrl.setPlaybackSpeedIdx(ctrl._BattleReplay__playbackSpeedModifiers.index(speed))

    def __togglePause(self):
        ctrl = BattleReplay.g_replayCtrl
        if ctrl.isFinished():
            return
        if ctrl.getPlaybackSpeedIdx() > 0:
            ctrl.setPlaybackSpeedIdx(0)
        else:
            ctrl.resetPlaybackSpeedIdx()

    def __setCamera(self, camera):
        ctrl = BattleReplay.g_replayCtrl
        current = self.__camera()
        if camera == current or ctrl._BattleReplay__isKillCamActive():
            return
        handler = BigWorld.player().inputHandler
        self.__look(False)
        if camera == 'fly':
            import Math
            ctrl._BattleReplay__replayCtrl.isControllingCamera = False
            handler.onControlModeChanged(CTRL_MODE_NAME.VIDEO, prevModeName=handler.ctrlModeName,
                                         camMatrix=Math.Matrix(BigWorld.camera().matrix))
            # the game's own pace crosses half the map in seconds; I and K still change it
            camera = handler.ctrl.camera
            camera._movementSensor.sensitivity = camera._verticalMovementSensor.sensitivity = 1.5
        else:
            if current == 'fly':
                handler.onControlModeChanged(CTRL_MODE_NAME.ARCADE, prevModeName=CTRL_MODE_NAME.VIDEO)
            if camera == 'saved':
                ctrl._BattleReplay__gotoBoundMode()
            else:
                ctrl._BattleReplay__gotoUnboundMode()
        self.__syncCursor(True)

    def __toggle(self):
        self.__open = not self.__open
        self.__drag = False
        self.__look(False)
        if self.__open:
            self.__syncCursor(True)
        else:
            self.__clear()
            self.__areas = []
            self.__rect = None
            BigWorld.player().setForcedGuiControlMode(GUI_CTRL_MODE_FLAG.CURSOR_DETACHED)
        self.__drawn = None
        self.__update()

    def __syncCursor(self, force=False):
        """The game takes the cursor away when its menu closes or Ctrl is released."""
        player = BigWorld.player()
        if force and player.isForcedGuiControlMode():
            player.setForcedGuiControlMode(GUI_CTRL_MODE_FLAG.CURSOR_DETACHED)
        if not player.isForcedGuiControlMode():
            player.setForcedGuiControlMode(GUI_CTRL_MODE_FLAG.GUI_ENABLED)

    def __look(self, enabled):
        self.__looking = enabled

    # -- input

    def handleKey(self, event):
        if not self.__ready():
            return False
        down, key = event.isKeyDown(), event.key
        if key == self.__key:
            if down and not event.isRepeatedEvent():
                self.__toggle()
            return True
        flying = self.__camera() == 'fly'
        if not self.__open:
            # a click would switch the free flight off
            return flying and key == Keys.KEY_LEFTMOUSE
        if key == Keys.KEY_LEFTMOUSE:
            return self.__click(down)
        if flying:
            if key == Keys.KEY_RIGHTMOUSE:
                self.__look(down)
                return True
            if not event.isRepeatedEvent():
                camera = BigWorld.player().inputHandler.ctrl.camera
                if key in FLY_KEYS and camera.handleKeyEvent(key, down):
                    return True
        return False

    def __click(self, down):
        if not down:
            if self.__drag:
                self.__drag = False
                self.__seek(self.__timeUnderCursor())
                self.__hoverChanged()
                return True
            return False
        if self.__rect is None or not cursorInside(self.__rect):
            return False
        if not BattleReplay.g_replayCtrl.isTimeWarpInProgress:
            if self.__track and cursorInside(self.__track[0]):
                self.__drag = True
                self.__hoverChanged()
            else:
                for rect, action in self.__areas:
                    if cursorInside(rect):
                        action()
                        self.__update()
                        break
        return True

    def handleMouse(self, event):
        if not self.__open or not self.__ready():
            return False
        if self.__looking:
            cursor = GUI.mcursor()
            position = cursor.position
            BigWorld.player().inputHandler.ctrl.camera.handleMouseEvent(event.dx, event.dy, 0)
            cursor.position = position
            return True
        self.__hoverChanged()
        self.__update()
        return self.__drag

    def __timeUnderCursor(self):
        x, y, w, h = self.__track[1]
        return max(0.0, min(1.0, (cursorPixels()[0] - x) / float(w))) * self.__length()

    # -- drawing

    @guarded
    def __update(self):
        if not self.__open:
            return
        if not self.__ready():
            if self.__drawn is not None:
                self.__clear()
                self.__drawn = None
                self.__rect = None
            return
        self.__findBattleStart()
        self.__syncCursor()
        if self.__cfg['scan_hits'] and not self.__scanFailed and not self.__hits.complete and self.__scan is None and \
                self.__hits.battleStart is not None and not BattleReplay.g_replayCtrl.isTimeWarpInProgress and \
                self.__battlePageReady():
            self.__startScan()
        ctrl = BattleReplay.g_replayCtrl
        state = (GUI.screenResolution(), ctrl.getPlaybackSpeedIdx(), self.__camera(), self.__hits.battleStart,
                 bool(ctrl.isTimeWarpInProgress), self.__hits.version)
        if state != self.__drawn:
            self.__drawn = state
            self.__draw()
        now, length = self.__now(), self.__length()
        x, y, w, h = self.__track[1]
        width = max(1, int(w * min(1.0, now / length)))
        shown = (width, int(now))
        if shown != self.__shown:
            self.__shown = shown
            self.__fill.size = (width, int(h))
            self.__dynamic.clear()
            self.__dynamic.text(self.__clock(now), self.__times[0], self.__times[1], self.__times[2], WHITE, 0.4)

    @staticmethod
    def __clock(seconds):
        return u'%d:%02d' % divmod(int(seconds), 60)

    def __draw(self):
        if self.__fonts is None:
            self.__fonts = Fonts()
            self.__static, self.__dynamic, self.__marker, self.__tip = [Layer(self.__fonts) for _ in xrange(4)]
        self.__clear()
        self.__shown = self.__hover = None
        self.__areas = []
        w, h = [int(v) for v in GUI.screenResolution()]
        k = max(0.7, min(h / 900.0, w / 1200.0))
        fonts, layer, tr = self.__fonts, self.__static, self.__tr
        ctrl = BattleReplay.g_replayCtrl
        size, small = fonts.pick(17 * k), fonts.pick(14 * k)
        pw, ph = int(900 * k), int(186 * k)
        px, py = (w - pw) / 2, h - ph - int(self.__cfg['replay_panel_bottom'] * k)
        self.__rect = (px, py, pw, ph)
        layer.image(RES + 'panel.png', px, py, pw, ph, 0.9)

        # timeline
        length = self.__length()
        clockWidth = fonts.width(self.__clock(length), size)
        tx, ty, th = px + 14 * k + clockWidth + 12 * k, py + 46 * k, max(4, int(8 * k))
        tw = pw - 2 * (tx - px)
        self.__track = ((tx - 6 * k, ty - 38 * k, tw + 12 * k, th + 52 * k), (int(tx), int(ty), int(tw), th))
        self.__times = (px + 14 * k, ty + (th - fonts.height(size)) / 2, size)
        layer.text(self.__clock(length), tx + tw + 12 * k, self.__times[1], size, GREY, 0.5)
        layer.image(RES + 'track.png', tx, ty, tw, th, 0.8)
        self.__fill = layer.image(RES + 'hover.png', tx, ty, 1, th, 0.7)
        if self.__hits.battleStart is not None:
            mark = max(2, int(2 * k))
            layer.image(RES + 'mark_start.png', tx + tw * self.__hits.battleStart / length, ty - 5 * k, mark, th + 10 * k, 0.6)
        self.__drawHits(tx, ty, tw, th, k, length)

        busy = ctrl.isTimeWarpInProgress
        now = self.__now
        bh, gap = 30 * k, 6 * k
        rows = []
        row = [(tr['begin'], lambda: self.__seek(0.0), False)]
        if self.__hits.battleStart is not None:
            row.append((tr['battle'], lambda: self.__seek(self.__hits.battleStart), False))
        row += [(u'-30 s', lambda: self.__seek(now() - 30), False), (u'-10 s', lambda: self.__seek(now() - 10), False),
                (tr['resume'] if ctrl.getPlaybackSpeedIdx() == 0 else tr['pause'], self.__togglePause,
                 ctrl.getPlaybackSpeedIdx() == 0),
                (u'+10 s', lambda: self.__seek(now() + 10), False), (u'+30 s', lambda: self.__seek(now() + 30), False)]
        if self.__hits.damage or self.__hits.kills:
            row += [(tr['hit_prev'], lambda: self.__seekHit(False), False),
                    (tr['hit_next'], lambda: self.__seekHit(True), False)]
        rows.append(row)
        current = ctrl._BattleReplay__playbackSpeedModifiers[ctrl.getPlaybackSpeedIdx()]
        row = [(tr['speed'], None, False)]
        for speed in self.SPEEDS:
            label = u'%dx' % speed if speed >= 1 else u'1/%d' % round(1 / speed)
            row.append((label, lambda speed=speed: self.__setSpeed(speed), speed == current))
        row.append((tr['camera'], None, False))
        for camera in ('saved', 'tank', 'fly'):
            row.append((tr['cam_' + camera], lambda camera=camera: self.__setCamera(camera), camera == self.__camera()))
        row.append((tr['hide'], self.__toggle, False))
        rows.append(row)
        for i, row in enumerate(rows):
            y = py + 84 * k + i * (bh + gap)
            widths = [fonts.width(label, small) for label, _, _ in row]
            room = pw - 28 * k - gap * (len(row) - 1)
            pad = max(0, min(26 * k, (room - sum(widths)) / len(row)))
            x = px + (pw - sum(widths) - pad * len(row) - gap * (len(row) - 1)) / 2
            for (label, action, active), width in zip(row, widths):
                bw = width + pad
                if action is not None:
                    texture = 'hover.png' if active else 'button_off.png' if busy else 'button.png'
                    layer.image(RES + texture, x, y, bw, bh, 0.6)
                    if not busy:
                        self.__areas.append(((x, y, bw, bh), action))
                colour = DARK if active and action else GREY if busy or action is None else WHITE
                layer.text(label, x + pad / 2, y + (bh - fonts.height(small)) / 2, small, colour, 0.5)
                x += bw + gap
        hint = tr['scanning'] if self.__scan else tr['seeking'] if busy else tr['fly_hint'] if self.__camera() == 'fly' else tr['panel_hint'] % self.__keyName
        hint = fonts.fit(hint, small, pw - 28 * k)
        layer.text(hint, px + (pw - fonts.width(hint, small)) / 2, py + ph - fonts.height(small) - 5 * k, small, GREY, 0.5)
        self.__hoverChanged()

    def __drawHits(self, x, y, w, h, k, length):
        """Bars like in a sound player: green for damage dealt, red for damage received, taller for more."""
        bar, step = max(3, int(5 * k)), max(5, int(7 * k))
        sums = {}
        for moment, dealt, amount in self.__hits.damage:
            slot = sums.setdefault(int(w * min(1.0, moment / length)) // step, [0, 0])
            slot[0 if dealt else 1] += amount
        tallest = max([sum(slot) for slot in sums.itervalues()] or [1])
        for slot, amounts in sums.iteritems():
            left, base = x + slot * step, y - 3 * k
            for name, amount in zip(('dealt', 'received'), amounts):
                if amount:
                    height = max(bar + 2, int(30 * k * amount / tallest))
                    cap = bar / 2.0
                    base -= height
                    self.__static.image(RES + name + '_top.png', left, base, bar, int(cap + 1), 0.6)
                    self.__static.image(RES + name + '.png', left, base + int(cap + 1), bar, height - 2 * int(cap + 1), 0.6)
                    self.__static.image(RES + name + '_bottom.png', left, base + height - int(cap + 1), bar, int(cap + 1), 0.6)
                    base -= max(1, int(k))
        size = int(22 * k)
        for moment in self.__hits.kills:
            self.__static.image(RES + 'kill.png', x + w * min(1.0, moment / length) - size / 2, y + h + 3 * k, size, size, 0.55)

    def __hoverChanged(self):
        if self.__rect is None or self.__marker is None:
            return
        hover = None
        if self.__track and (self.__drag or cursorInside(self.__track[0])):
            hover = ('time', int(self.__timeUnderCursor()))
        else:
            for rect, _ in self.__areas:
                if cursorInside(rect):
                    hover = ('button', rect)
        if hover == self.__hover:
            return
        self.__hover = hover
        self.__marker.clear()
        self.__tip.clear()
        if hover is None:
            return
        k = self.__rect[2] / 900.0
        if hover[0] == 'button':
            frame(self.__marker, hover[1], max(1, int(2 * k)))
            return
        x, y, w, h = self.__track[1]
        at = x + w * hover[1] / self.__length()
        self.__marker.image(RES + 'mark_start.png', at - 1, y - 7 * k, max(2, int(3 * k)), h + 14 * k, 0.3)
        text, size = self.__clock(hover[1]), self.__fonts.pick(17 * k)
        tw, th = self.__fonts.width(text, size) + 14 * k, self.__fonts.height(size) + 6 * k
        self.__tip.image(RES + 'back.png', at - tw / 2, self.__rect[1] - th - 2 * k, tw, th, 0.3)
        self.__tip.text(text, at - tw / 2 + 7 * k, self.__rect[1] - th + k, size, WHITE, 0.2)


def takeNext():
    """The replay chosen before the game restarted. The note is removed first, so that a
    replay which breaks the game cannot do it again on the next start."""
    try:
        if os.path.isfile(NEXT):
            with open(NEXT, 'rb') as f:
                stored = json.loads(f.read())
            os.remove(NEXT)
            name = os.path.basename(stored['file'])
            if 0 <= time.time() - stored['time'] < NEXT_VALID and os.path.isfile(os.path.join(REPLAYS, name)):
                return name
    except Exception:
        LOG_CURRENT_EXCEPTION()
    return None


class Browser(object):
    """A client that has been connected to the server crashes when it starts a replay, so
    from the garage the game is restarted and the replay starts before it logs in."""

    appLoader = dependency.descriptor(IAppLoader)
    connectionMgr = dependency.descriptor(IConnectionManager)
    loginManager = dependency.descriptor(ILoginManager)

    def __init__(self):
        self.__cfg = loadConfig()
        self.__key = getattr(Keys, str(self.__cfg['hotkey']), Keys.KEY_F9)
        self.__tr = PL if getClientLanguage() == 'pl' else EN
        self.__fonts = self.__replays = None
        self.__button = self.__list = self.__marker = self.__note = None
        self.__buttonRect = None
        self.__areas = []
        self.__hover = None
        self.__screen = None
        self.__page = 0
        self.__pages = 1
        self.__pending = None
        self.__online = False
        self.__queued = takeNext()
        self.__opened = False
        self.__player = Player(self.__onReplayFinished)
        self.__panel = ReplayPanel(self.__cfg, self.__key, self.__tr)
        self.appLoader.onGUISpaceEntered += self.__onSpaceEntered
        self.appLoader.onGUISpaceLeft += self.__onSpaceLeft
        self.connectionMgr.onConnected += self.__onOnline
        self.loginManager.onConnectionInitiated += self.__onOnline
        if self.__queued:
            LOG_NOTE('[replay_browser] restarted for', self.__queued)
            # the first login screen after a start logs in by itself
            base_wgc_mode._g_firstEntry = False

    # -- game events

    def __onOnline(self, *_):
        self.__online = True

    @guarded
    def __onSpaceEntered(self, spaceID):
        if self.__player.active:
            return
        if spaceID == SPACE.LOGIN and self.__queued:
            BigWorld.callback(0.1, lambda: self.__playQueued(0, 0))
            return
        self.__drawButton()

    @guarded
    def __onSpaceLeft(self, spaceID):
        self.close()
        self.__hideButton()

    @guarded
    def __onReplayFinished(self):
        self.__panel.detach()
        self.__drawButton()
        self.open()

    def handleKey(self, event):
        if BattleReplay.isPlaying():
            return self.__panel.handleKey(event)
        if self.__player.active:
            return False
        if not self.__opened:
            if not event.isKeyDown() or event.isRepeatedEvent():
                return False
            if event.key == self.__key and not (event.isAltDown() or event.isCtrlDown() or event.isShiftDown()):
                return self.open()
            if event.key == Keys.KEY_LEFTMOUSE and self.__buttonRect and cursorInside(self.__buttonRect):
                return self.open()
            return False
        if event.isKeyDown():
            if event.key == Keys.KEY_ESCAPE or event.key == self.__key and not event.isRepeatedEvent():
                self.close()
                self.__drawButton()
            elif event.key in (Keys.KEY_PGDN, Keys.KEY_RIGHTARROW, Keys.KEY_DOWNARROW):
                self.__turn(1)
            elif event.key in (Keys.KEY_PGUP, Keys.KEY_LEFTARROW, Keys.KEY_UPARROW):
                self.__turn(-1)
            elif event.key == Keys.KEY_LEFTMOUSE:
                area = self.__areaUnderCursor()
                if area is not None:
                    area[1]()
        return True

    def handleMouse(self, event):
        if BattleReplay.isPlaying():
            return self.__panel.handleMouse(event)
        if not self.__opened or self.__player.active:
            return False
        if self.__screen != GUI.screenResolution():
            self.__draw()
        if event.dz:
            self.__turn(-1 if event.dz > 0 else 1)
        self.__updateHover()
        return True

    # -- actions

    def open(self):
        if self.__opened or not self.__allowed():
            return False
        if self.__replays is None:
            self.__replays = Replays()
        self.__replays.scan()
        self.__opened = True
        self.__pending = None
        self.__hideButton()
        self.__draw()
        return True

    def close(self):
        self.__opened = False
        self.__areas = []
        self.__hover = None
        for layer in (self.__list, self.__marker, self.__note):
            if layer is not None:
                layer.clear()

    def __allowed(self):
        return self.appLoader.getSpaceID() in (SPACE.LOGIN, SPACE.LOBBY)

    def __turn(self, step):
        page = max(0, min(self.__pages - 1, self.__page + step))
        if page != self.__page:
            self.__page = page
            self.__pending = None
            self.__draw()

    def __choose(self, index):
        info = self.__replays.info(index)
        inGarage = self.appLoader.getSpaceID() == SPACE.LOBBY
        restart = inGarage or self.__online
        if not info['ok']:
            self.__say(self.__tr['broken'], RED)
            return
        if inGarage and self.__inQueue():
            self.__say(self.__tr['busy'], RED)
            return
        if (restart or info['other']) and self.__pending != info['file']:
            self.__pending = info['file']
            if restart and info['other']:
                self.__say(self.__tr['ask_both'] % info['version'], GOLD)
            elif restart:
                self.__say(self.__tr['ask_garage'], GOLD)
            else:
                self.__say(self.__tr['ask_version'] % info['version'], GOLD)
            return
        self.__pending = None
        if restart:
            self.__say(self.__tr['leaving'], GOLD)
            BigWorld.callback(0.2, lambda: self.__restart(info['file']))
        else:
            self.__start(info['file'])

    def __restart(self, name):
        """The same steps as after changing settings that need a restart."""
        try:
            with open(NEXT, 'wb') as f:
                f.write(json.dumps({'file': name, 'time': time.time()}))
            LOG_NOTE('[replay_browser] restarting for', name)
            BigWorld.savePreferences()
            WGC.notifyRestart()
            BigWorld.worldDrawEnabled(False)
            BigWorld.restartGame()
        except Exception:
            LOG_CURRENT_EXCEPTION()
            self.__say(self.__tr['failed'], RED)

    @guarded
    def __playQueued(self, tries, ready):
        """Waits for the login screen. Steps are counted, because the game's clock jumps when it loads."""
        if self.__online or self.appLoader.getSpaceID() != SPACE.LOGIN or tries > 600:
            self.__queued = None
            self.__drawButton()
            return
        ready = ready + 1 if self.__loginReady() else 0
        if ready < 10:
            BigWorld.callback(0.1, lambda: self.__playQueued(tries + 1, ready))
            return
        name, self.__queued = self.__queued, None
        self.__start(name)

    def __loginReady(self):
        app = self.appLoader.getDefLobbyApp()
        container = app.containerManager.getContainer(WindowLayer.VIEW) if app and app.containerManager else None
        return container is not None and container.getView() is not None

    def __start(self, name):
        self.close()
        self.__hideButton()
        if not self.__player.play(name):
            self.open()
            self.__say(self.__tr['failed'], RED)

    @staticmethod
    def __inQueue():
        try:
            from gui.prb_control.dispatcher import g_prbLoader
            dispatcher = g_prbLoader.getDispatcher()
            return dispatcher is not None and dispatcher.getFunctionalState().isNavigationDisabled()
        except Exception:
            LOG_CURRENT_EXCEPTION()
            return False

    # -- drawing

    def __prepare(self):
        if self.__fonts is None:
            self.__fonts = Fonts()
            self.__button, self.__list, self.__marker, self.__note = [Layer(self.__fonts) for _ in xrange(4)]
        self.__screen = GUI.screenResolution()
        w, h = self.__screen
        return int(w), int(h), max(0.7, min(h / 900.0, w / 1200.0))

    def __hideButton(self):
        self.__buttonRect = None
        if self.__button is not None:
            self.__button.clear()

    def __drawButton(self):
        self.__hideButton()
        space = self.appLoader.getSpaceID()
        if self.__opened or not self.__allowed():
            return
        if not self.__cfg['login_button' if space == SPACE.LOGIN else 'garage_button']:
            return
        w, h, k = self.__prepare()
        size = self.__fonts.pick(20 * k)
        text = self.__tr['button']
        bw, bh = self.__fonts.width(text, size) + 32 * k, 40 * k
        if space == SPACE.LOGIN:
            x, y = w - bw - 24 * k, h - bh - 24 * k
        else:
            px, py = self.__cfg['garage_button_position']
            x, y = (w - bw) * max(0.0, min(1.0, px)), (h - bh) * max(0.0, min(1.0, py))
        self.__buttonRect = (x, y, bw, bh)
        self.__button.image(RES + 'button.png', x, y, bw, bh, 0.09)
        self.__button.text(text, x + 16 * k, y + (bh - self.__fonts.height(size)) / 2, size, WHITE, 0.08)

    def __draw(self):
        w, h, k = self.__prepare()
        self.__list.clear()
        self.__marker.clear()
        self.__note.clear()
        self.__areas = []
        self.__hover = None
        tr, fonts, layer = self.__tr, self.__fonts, self.__list
        margin, gap = 40 * k, 16 * k
        big, normal, small = fonts.pick(35 * k), fonts.pick(20 * k), fonts.pick(17 * k)
        layer.image(RES + 'back.png', 0, 0, w, h, 0.9)
        layer.text(tr['title'], margin, 22 * k, big, WHITE, 0.5)
        layer.text(tr['count'] % len(self.__replays.names), margin + fonts.width(tr['title'], big) + 18 * k,
                   22 * k + fonts.height(big) - fonts.height(small) - 5 * k, small, GREY, 0.5)
        closeWidth = fonts.width(tr['close'], normal) + 36 * k
        self.__drawAction(tr['close'], w - margin - closeWidth, 24 * k, closeWidth, 42 * k, normal, self.__closeByUser)

        top, bottom = 88 * k, h - 76 * k
        columns = max(2, int((w - 2 * margin + gap) / (270 * k + gap)))
        cw = (w - 2 * margin - gap * (columns - 1)) / columns
        labels = fonts.height(normal) + 2 * fonts.height(small) + 16 * k
        rows = max(1, int((bottom - top + gap) / (cw * 0.47 + labels + gap)))
        ch = (bottom - top - gap * (rows - 1)) / rows
        perPage = rows * columns
        total = len(self.__replays.names)
        self.__pages = max(1, (total + perPage - 1) / perPage)
        self.__page = min(self.__page, self.__pages - 1)
        for i in xrange(self.__page * perPage, min(total, (self.__page + 1) * perPage)):
            row, column = divmod(i - self.__page * perPage, columns)
            x, y = int(margin + column * (cw + gap)), int(top + row * (ch + gap))
            self.__drawCard(i, x, y, int(cw), int(ch), int(ch - labels), normal, small, k)
        if not total:
            layer.text(tr['empty'], margin, top + 20 * k, normal, GREY, 0.5)
        if self.__pages > 1:
            y, bh = h - 58 * k, 42 * k
            bw = max(fonts.width(tr['prev'], normal), fonts.width(tr['next'], normal)) + 36 * k
            page = tr['page'] % (self.__page + 1, self.__pages)
            pageWidth = fonts.width(page, normal)
            x = w - margin - bw
            self.__drawAction(tr['next'], x, y, bw, bh, normal, lambda: self.__turn(1), self.__page < self.__pages - 1)
            x -= pageWidth + 20 * k
            layer.text(page, x, y + (bh - fonts.height(normal)) / 2, normal, GREY, 0.5)
            x -= bw + 20 * k
            self.__drawAction(tr['prev'], x, y, bw, bh, normal, lambda: self.__turn(-1), self.__page > 0)
        self.__updateHover()

    def __closeByUser(self):
        self.close()
        self.__drawButton()

    def __drawAction(self, text, x, y, w, h, size, action, enabled=True):
        self.__list.image(RES + ('button.png' if enabled else 'button_off.png'), x, y, w, h, 0.6)
        self.__list.text(text, x + (w - self.__fonts.width(text, size)) / 2, y + (h - self.__fonts.height(size)) / 2,
                         size, WHITE if enabled else GREY, 0.5)
        if enabled:
            self.__areas.append(((x, y, w, h), action))

    def __drawCard(self, index, x, y, w, h, picture, normal, small, k):
        info, layer, fonts = self.__replays.info(index), self.__list, self.__fonts
        layer.image(RES + 'card.png', x, y, w, h, 0.8)
        if info['mapPicture']:
            layer.image(info['mapPicture'], x, y, w, picture, 0.75)
            layer.image(RES + 'shade.png', x, y, w, picture, 0.7)
        if info['picture']:
            pw = min(w, picture * 4 / 3)
            ph = pw * 3 / 4
            layer.image(info['picture'], x + (w - pw) / 2, y + picture - ph, pw, ph, 0.65)
        tx, ty, room = x + 12 * k, y + picture + 6 * k, w - 24 * k
        if not info['ok']:
            layer.text(fonts.fit(self.__text(info['file']), normal, room), tx, ty, normal, WHITE, 0.5)
            layer.text(fonts.fit(self.__tr['broken'], small, room), tx, ty + fonts.height(normal), small, RED, 0.5)
        else:
            layer.text(fonts.fit(info['tank'], normal, room), tx, ty, normal, WHITE, 0.5)
            ty += fonts.height(normal)
            layer.text(fonts.fit(info['map'], small, room), tx, ty, small, GREY, 0.5)
            ty += fonts.height(small)
            layer.text(info['date'], tx, ty, small, GREY, 0.5)
            if info['other']:
                text = fonts.fit(self.__tr['other'] % info['version'], small, room)
                layer.image(RES + 'back.png', x, y, w, fonts.height(small) + 8 * k, 0.6)
                layer.text(text, tx, y + 4 * k, small, GOLD, 0.5)
        self.__areas.append(((x, y, w, h), lambda: self.__choose(index)))

    @staticmethod
    def __text(name):
        return name if isinstance(name, unicode) else name.decode('mbcs', 'replace')

    def __say(self, text, colour):
        w, h, k = self.__prepare()
        self.__note.clear()
        size = self.__fonts.pick(20 * k)
        room = w - 480 * k if self.__pages > 1 else w - 80 * k
        self.__note.text(self.__fonts.fit(text, size, room), 40 * k, h - 58 * k + (42 * k - self.__fonts.height(size)) / 2,
                         size, colour, 0.4)

    # -- cursor

    def __areaUnderCursor(self):
        for area in self.__areas:
            if cursorInside(area[0]):
                return area
        return None

    def __updateHover(self):
        area = self.__areaUnderCursor()
        rect = area[0] if area else None
        if rect == self.__hover:
            return
        self.__hover = rect
        self.__marker.clear()
        if rect:
            frame(self.__marker, rect, max(2, int(self.__screen[1] / 450)))


g_browser = None


def _hook(name, method):
    original = getattr(game, name)

    def handler(event):
        try:
            if g_browser is not None and method(event):
                return True
        except Exception:
            LOG_CURRENT_EXCEPTION()
        return original(event)

    setattr(game, name, handler)


@guarded
def init():
    global g_browser
    g_browser = Browser()
    _hook('handleKeyEvent', g_browser.handleKey)
    _hook('handleMouseEvent', g_browser.handleMouse)
    LOG_NOTE('[replay_browser] ready, version', VERSION)
