"""Steuerung: Lampen folgen der (echten oder simulierten) Sonne."""

from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from itertools import islice
import logging
from typing import Any

from astral import Observer

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_MAX_COLOR_TEMP_KELVIN,
    ATTR_MIN_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ATTR_SUPPORTED_COLOR_MODES,
    ATTR_XY_COLOR,
    ATTR_TRANSITION,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import (
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.event import (
    async_track_point_in_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.color import (
    color_RGB_to_hsv,
    color_RGB_to_xy,
    color_temperature_to_rgb,
    color_xy_to_hs,
)

from .const import (
    BRIGHTNESS_TOLERANCE,
    CONF_ALARM_ENTITY,
    CONF_AUTO_ON,
    CONF_DAY_ENTITY,
    CONF_EVENING_SCENE,
    CONF_MORNING_SCENE,
    CONF_EVENING_STYLE,
    CONF_STYLE,
    STYLE_HUE_SCENE,
    CONF_DAY_KELVIN,
    CONF_EARLIEST,
    CONF_EVENING,
    CONF_MORNING,
    CONF_ADAPTIVE_LIGHTING,
    AL_DOMAIN,
    CONF_EVENING_MIN,
    CONF_MORNING_MIN,
    CONF_EVENING_MINUTES,
    CONF_EVENING_OFF,
    CONF_EVENING_TIME,
    CONF_FADE_MINUTES,
    CONF_GRADIENT,
    CONF_LIGHTS,
    CONF_MAX_BRIGHTNESS,
    CONF_MODE,
    CONF_OFF_AT_END,
    CONF_OVERRIDE,
    CONF_WAKE_MINUTES,
    CONF_WEEKDAYS,
    DEFAULTS,
    GRADIENT_NATURAL,
    GRADIENT_SKY,
    GRADIENTS,
    HUE_TOLERANCE,
    INTERVAL,
    JOIN_TRANSITION,
    KIND_EVENING,
    KIND_MORNING,
    MODE_ALARM,
    MODE_ALARM_DAILY,
    DEFAULT_WAKE_TIME,
    WEEKDAYS,
)
from .curve import (
    END_ELEVATION,
    START_ELEVATION,
    Look,
    look_at,
    look_in_room,
    sun_elevation,
    sunrise_window,
    sunset_window,
)

_LOGGER = logging.getLogger(__name__)
# Ab dieser Sonnenhöhe läuft die Farbe in die von Adaptive Lighting über
BLEND_FROM_ELEVATION = 0.0
COLOR_MODES = {
    ColorMode.HS,
    ColorMode.RGB,
    ColorMode.RGBW,
    ColorMode.RGBWW,
    ColorMode.XY,
}


@dataclass(frozen=True)
class Session:
    """Ein Ablauf: morgens, abends, Simulation oder Schlummern."""

    kind: str
    start: datetime
    end: datetime  # Sonne ganz da (abends: ganz weg)
    fade: timedelta  # danach Übergang zum Tageslicht
    real_sun: bool  # echte Sonnenhöhe statt gleichmäßigem Verlauf
    low: float = START_ELEVATION
    high: float = END_ELEVATION
    # Wecker: echter Verlauf des Tages, auf die Vorlaufzeit gestaucht
    anchor: datetime | None = None
    scale: float = 1.0

    @property
    def ends(self) -> datetime:
        """Ende inklusive Übergang zum Tageslicht."""
        return self.end + self.fade

    @property
    def step(self) -> timedelta:
        """Kurze Abläufe brauchen kleinere Schritte."""
        if self.real_sun and self.anchor is None:
            return INTERVAL
        return min(INTERVAL, max(timedelta(seconds=2), (self.end - self.start) / 120))

    def elevation(self, now: datetime, observer: Observer) -> float:
        """Sonnenhöhe, die gerade gezeigt wird."""
        if self.anchor is not None:
            moment = self.anchor + (min(max(now, self.start), self.end) - self.start) * self.scale
            return sun_elevation(observer, moment)
        if self.real_sun:
            return sun_elevation(observer, now)
        part = (now - self.start) / (self.end - self.start)
        return self.low + (self.high - self.low) * min(1.0, max(0.0, part))


class SunriseController:
    """Führt eine Gruppe von Lampen durch Sonnenauf- und -untergang."""

    def __init__(self, hass: HomeAssistant, options: dict[str, Any]) -> None:
        self.hass = hass
        self.options = {**DEFAULTS, **options}
        if CONF_EVENING_STYLE not in options:
            # ältere Einstellungen: abends wie morgens
            self.options[CONF_EVENING_STYLE] = self.options[CONF_STYLE]
        self.lights: list[str] = self.options[CONF_LIGHTS]
        self.enabled = False
        self.planned: Session | None = None  # nächster geplanter Ablauf
        self.next_morning: Session | None = None
        self.elevation: float | None = None
        self.look: Look | None = None
        self.following: set[str] = set()
        self.manual: set[str] = set()
        self.update_listeners: list[Callable[[], None]] = []
        self.event_listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self.wake_time = time.fromisoformat(DEFAULT_WAKE_TIME)  # eigene Weckzeit
        self.alarm_at: datetime | None = None  # nächster Wecker (Entität „Nächster Wecker“)
        self._active: Session | None = None  # Ablauf, dem die Lampen gerade folgen
        self._announced: tuple[datetime, str] | None = None
        self._woke: tuple[datetime, str] | None = None
        self._contexts: deque[str] = deque(maxlen=500)
        self._sent: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        self._unsub_timer: Callable[[], None] | None = None
        self._unsub_lights: Callable[[], None] | None = None
        self._unsub_watch: list[Callable[[], None]] = []
        self._lock = asyncio.Lock()

    # ---- Zustand -----------------------------------------------------------

    @callback
    def on_update(self) -> None:
        """Entitäten über einen neuen Stand informieren."""
        for listener in list(self.update_listeners):
            listener()

    @callback
    def _fire(self, event_type: str, **data: Any) -> None:
        for listener in list(self.event_listeners):
            listener(event_type, data)

    @property
    def session(self) -> Session | None:
        """Der Ablauf, der gerade läuft."""
        planned, now = self.planned, dt_util.utcnow()
        if (
            self.enabled
            and planned is not None
            and planned.start <= now < planned.ends
            and not self._skipped(planned)
        ):
            return planned
        return None

    @property
    def running(self) -> bool:
        """Werden Lampen gerade geführt?"""
        return self.session is not None

    @property
    def progress(self) -> float | None:
        """Fortschritt des laufenden Ablaufs in Prozent."""
        session = self.session
        if session is None or self.elevation is None:
            return None
        part = (self.elevation - START_ELEVATION) / (END_ELEVATION - START_ELEVATION)
        if session.kind == KIND_EVENING:
            part = 1 - part
        return round(min(1.0, max(0.0, part)) * 100)

    @property
    def alarm(self) -> datetime | None:
        """Nächster Wecker (aus dem Helfer oder der eigenen Entität), None wenn keiner."""
        moment = self.alarm_at
        if entity_id := self.options.get(CONF_ALARM_ENTITY):
            state = self.hass.states.get(entity_id)
            moment = dt_util.parse_datetime(state.state) if state else None
            if moment is not None and moment.tzinfo is None:
                moment = moment.replace(tzinfo=dt_util.get_default_time_zone())
        if moment is None or moment <= dt_util.utcnow():
            return None
        return dt_util.as_utc(moment)

    @property
    def _observer(self) -> Observer:
        config = self.hass.config
        return Observer(config.latitude, config.longitude, 0)

    @property
    def _fade(self) -> timedelta:
        return timedelta(minutes=self.options[CONF_FADE_MINUTES])

    def _day_off(self) -> bool:
        """Freier Tag laut Entität (aus = heute kein Sonnenaufgang)."""
        entity_id = self.options.get(CONF_DAY_ENTITY)
        state = self.hass.states.get(entity_id) if entity_id else None
        return state is not None and state.state == STATE_OFF

    def _skipped(self, session: Session) -> bool:
        if session.kind != KIND_MORNING:
            return False
        return self._day_off()

    # ---- Ein und Aus -------------------------------------------------------

    async def async_enable(self, *, turn_on: bool) -> None:
        """Einschalten. Läuft ein Ablauf schon, sofort einsteigen."""
        self.enabled = True
        self._watch()
        self._release()
        await self._async_resume(turn_on=turn_on)
        self.on_update()

    @callback
    def async_disable(self) -> None:
        """Ausschalten."""
        self.async_shutdown()

    @callback
    def async_shutdown(self) -> None:
        """Alle Timer beenden."""
        self.enabled = False
        self._cancel_timer()
        if self._unsub_lights:
            self._unsub_lights()
            self._unsub_lights = None
        while self._unsub_watch:
            self._unsub_watch.pop()()
        self._release()

    @callback
    def _release(self) -> None:
        """Alle Lampen loslassen."""
        self.following.clear()
        self.manual.clear()
        self._sent.clear()
        self.look = None
        self.elevation = None
        self._active = None

    @callback
    def _watch(self) -> None:
        """Lampen, Weckzeit-Entität und Tag-Entität beobachten."""
        if self._unsub_lights is None:
            self._unsub_lights = async_track_state_change_event(
                self.hass, self.lights, self._async_light_changed
            )
        if self._unsub_watch:
            return
        watched = [
            entity_id
            for entity_id in (
                self.options.get(CONF_ALARM_ENTITY),
                self.options.get(CONF_DAY_ENTITY),
            )
            if entity_id
        ]
        if watched:
            self._unsub_watch.append(
                async_track_state_change_event(self.hass, watched, self._async_replan_idle)
            )

    async def _async_replan_idle(self, _event: Event | None = None) -> None:
        """Weckzeit oder Tag geändert: neu planen, ohne einen Ablauf zu stören."""
        if not self.enabled:
            return
        session = self.session
        if session is None:
            await self._async_resume(turn_on=True)
        elif (
            session.kind == KIND_MORNING
            and self.options[CONF_MODE] == MODE_ALARM
        ):
            await self._async_reschedule()
        else:
            # z. B. Sonnenuntergang läuft: nur die Anzeige des nächsten Morgens
            # aktualisieren, der Plan folgt am Ende des Ablaufs
            now = dt_util.utcnow()
            mornings = (
                islice((s for s in self._mornings() if now < s.ends), 2)
                if self.options[CONF_MORNING]
                else ()
            )
            self.next_morning = next(
                (s for s in mornings if not self._skipped(s)), None
            )
        self.on_update()

    async def async_set_wake_time(self, value: time) -> None:
        """Eigene Weckzeit ändern und neu planen."""
        if value == self.wake_time:
            return
        self.wake_time = value
        await self._async_replan_for(MODE_ALARM_DAILY)

    async def _async_replan_for(self, mode: str) -> None:
        """Nach einer neuen Weckzeit neu planen, auch mitten im Aufgang."""
        session = self.session
        if session is None:
            await self._async_replan_idle()
        elif (
            session.kind == KIND_MORNING
            and self.options[CONF_MODE] == mode
        ):
            await self._async_reschedule()
        self.on_update()

    async def _async_reschedule(self) -> None:
        """Weckzeit während des Aufgangs geändert: die neue Zeit gilt sofort.

        Liegt die neue Zeit noch im Ablauf, springen die Leuchten auf den neuen
        Stand. Beginnt der Aufgang erst später, gehen die geführten Leuchten aus
        und starten zur neuen Zeit neu.
        """
        lights = sorted(e for e in self.following if self._is_on(e))
        self._cancel_timer()
        self._release()
        self._plan()
        if self.session is not None:
            await self._async_begin(turn_on=False)
            # Leuchten, die gerade folgten, auch dann übernehmen, wenn
            # „Eingeschaltete Leuchten übernehmen“ aus ist
            missing = set(lights) - self.following
            if missing:
                self.following |= missing
                await self._async_apply(missing, JOIN_TRANSITION, self.session)
        elif lights:
            await self._async_call(SERVICE_TURN_OFF, lights, {ATTR_TRANSITION: JOIN_TRANSITION})

    async def async_set_alarm(self, value: datetime | None) -> None:
        """Nächsten Wecker setzen, z. B. vom iPhone, und neu planen."""
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=dt_util.get_default_time_zone())
        new = dt_util.as_utc(value) if value is not None else None
        if new == self.alarm_at:
            return
        self.alarm_at = new
        if self.options.get(CONF_ALARM_ENTITY):
            self.on_update()
            return
        await self._async_replan_for(MODE_ALARM)

    async def _async_resume(self, *, turn_on: bool) -> None:
        """Zurück zum Plan: planen und bei Bedarf gleich einsteigen."""
        self._plan()
        if self.session is not None:
            await self._async_begin(turn_on=turn_on)

    @callback
    def _cancel_timer(self) -> None:
        if self._unsub_timer:
            self._unsub_timer()
            self._unsub_timer = None

    # ---- Planung: bis zum nächsten Beginn läuft kein Takt ------------------

    @callback
    def _plan(self) -> None:
        """Nächsten Ablauf suchen und einen einzelnen Timer stellen."""
        self._cancel_timer()
        now = dt_util.utcnow()
        sessions: list[Session] = []
        if self.options[CONF_MORNING]:
            sessions += islice((s for s in self._mornings() if now < s.ends), 2)
        if self.options[CONF_EVENING]:
            sessions += islice((s for s in self._evenings() if now < s.ends), 2)
        sessions.sort(key=lambda s: s.start)
        self.planned = sessions[0] if sessions else None
        self.next_morning = next(
            (s for s in sessions if s.kind == KIND_MORNING and not self._skipped(s)),
            None,
        )
        planned = self.planned
        if planned is None:
            return
        if now < planned.start:
            self._unsub_timer = async_track_point_in_time(
                self.hass, self._async_start, planned.start
            )
        elif self._skipped(planned):
            self._unsub_timer = async_track_point_in_time(
                self.hass, self._async_after_skip, planned.ends
            )

    def _days(self) -> Iterator[date]:
        """Tage ab gestern."""
        today = dt_util.now().date()
        for offset in range(-1, 367):
            yield today + timedelta(days=offset)

    def _workdays(self) -> Iterator[date]:
        for day in self._days():
            if WEEKDAYS[day.weekday()] in self.options[CONF_WEEKDAYS]:
                yield day

    def _mornings(self) -> Iterator[Session]:
        mode = self.options[CONF_MODE]
        if mode == MODE_ALARM_DAILY:
            yield from self._daily_mornings()
            return
        alarms: dict[date, Session] = {}
        if mode == MODE_ALARM:
            # iPhone-Wecker; an Tagen ohne Wecker folgt das Licht der Sonne
            for session in islice(self._alarm_mornings(), 3):
                alarms[dt_util.as_local(session.end).date()] = session
        for day in self._days():
            if (alarm := alarms.get(day)) is not None:
                yield alarm
            elif (session := self._sun_morning(day)) is not None:
                yield session

    def _sun_morning(self, day: date) -> Session | None:
        """Echte Sonne an diesem Tag, ab der Morgendämmerung."""
        if WEEKDAYS[day.weekday()] not in self.options[CONF_WEEKDAYS]:
            return None
        if (window := sunrise_window(self._observer, day)) is None:
            return None
        zone = dt_util.get_default_time_zone()
        earliest = time.fromisoformat(self.options[CONF_EARLIEST])
        first = dt_util.as_utc(datetime.combine(day, earliest, tzinfo=zone))
        start, end = max(window[0], first), window[1]
        if start >= end:
            return None
        return Session(KIND_MORNING, start, end, self._fade, real_sun=True)

    def _alarm_session(self, alarm: datetime) -> Session:
        """Sonnenaufgang zur Weckzeit: echter Verlauf dieses Tages in der Vorlaufzeit."""
        lead = timedelta(minutes=self.options[CONF_WAKE_MINUTES])
        if window := sunrise_window(self._observer, dt_util.as_local(alarm).date()):
            return Session(
                KIND_MORNING,
                alarm - lead,
                alarm,
                self._fade,
                real_sun=True,
                anchor=window[0],
                scale=(window[1] - window[0]) / lead,
            )
        return Session(KIND_MORNING, alarm - lead, alarm, self._fade, real_sun=False)

    def _daily_mornings(self) -> Iterator[Session]:
        """Eigene Weckzeit: jeden Tag zur selben Uhrzeit ganz hell."""
        zone = dt_util.get_default_time_zone()
        for day in self._days():
            alarm = dt_util.as_utc(datetime.combine(day, self.wake_time, tzinfo=zone))
            yield self._alarm_session(alarm)

    def _alarm_mornings(self) -> Iterator[Session]:
        """Wecker: so beginnen, dass es zur Weckzeit ganz hell ist."""
        zone = dt_util.get_default_time_zone()
        same_every_day: time | None = None
        if entity_id := self.options.get(CONF_ALARM_ENTITY):
            # fremde Entität statt „Nächster Wecker“
            state = self.hass.states.get(entity_id)
            value = state.state if state else None
            if value and (moment := dt_util.parse_datetime(value)):
                # feste Weckzeit mit Datum, z. B. nächster Wecker vom Handy
                if moment.tzinfo is None:
                    moment = moment.replace(tzinfo=zone)
                alarm = dt_util.as_utc(moment)
                yield self._alarm_session(alarm)
                return
            if value and (clock := dt_util.parse_time(value)):
                same_every_day = clock
            else:
                return  # Entität ohne Weckzeit (z. B. kein Wecker gestellt)
        if same_every_day is not None:
            for day in self._workdays():
                alarm = dt_util.as_utc(datetime.combine(day, same_every_day, tzinfo=zone))
                yield self._alarm_session(alarm)
            return
        if (alarm := self.alarm_at) is not None:
            yield self._alarm_session(alarm)

    def _evenings(self) -> Iterator[Session]:
        """Abends jeden Tag: feste Uhrzeit und Dauer, sonst echte Sonne von +6° bis -6°."""
        if clock := self.options.get(CONF_EVENING_TIME):
            zone = dt_util.get_default_time_zone()
            length = timedelta(minutes=self.options[CONF_EVENING_MINUTES])
            for day in self._days():
                start = dt_util.as_utc(
                    datetime.combine(day, time.fromisoformat(clock), tzinfo=zone)
                )
                yield Session(
                    KIND_EVENING,
                    start,
                    start + length,
                    timedelta(0),
                    real_sun=False,
                    low=END_ELEVATION,
                    high=START_ELEVATION,
                )
            return
        for day in self._days():
            if window := sunset_window(self._observer, day):
                yield Session(
                    KIND_EVENING, window[0], window[1], timedelta(0), real_sun=True
                )

    async def _async_start(self, _now: datetime) -> None:
        self._unsub_timer = None
        planned = self.planned
        if planned is not None and self._skipped(planned):
            self._fire("skipped", day_off=self._day_off())
            self._unsub_timer = async_track_point_in_time(
                self.hass, self._async_after_skip, planned.ends
            )
            self.on_update()
            return
        await self._async_begin(turn_on=True)

    async def _async_after_skip(self, _now: datetime) -> None:
        self._unsub_timer = None
        if not self.following:
            self._plan()
        self.on_update()

    async def _async_begin(self, *, turn_on: bool) -> None:
        """Lampen übernehmen und den Takt starten."""
        session = self.session
        if session is None:
            return
        self._cancel_timer()
        self._unsub_timer = async_track_time_interval(
            self.hass, self._async_tick, session.step
        )
        morning = session.kind == KIND_MORNING
        joining = set()
        for entity_id in self.lights:
            state = self.hass.states.get(entity_id)
            if state is None:
                continue
            if (state.state == STATE_ON and self.options[CONF_OVERRIDE]) or (
                morning
                and state.state == STATE_OFF
                and turn_on
                and self.options[CONF_AUTO_ON]
            ):
                joining.add(entity_id)
        self.following |= joining
        self._active = session
        await self._async_pause_adaptive(joining)
        key = (session.start, session.kind)
        if self._announced != key:
            self._announced = key
            self._fire("sunrise_started" if morning else "sunset_started")
        await self._async_apply(joining, JOIN_TRANSITION, session)

    # ---- Ablauf ------------------------------------------------------------

    async def _async_light_changed(self, event: Event[EventStateChangedData]) -> None:
        """Später eingeschaltete Lampen einklinken, ausgeschaltete loslassen."""
        entity_id = event.data["entity_id"]
        old, new = event.data["old_state"], event.data["new_state"]
        session = self.session
        if new is None or session is None:
            return
        was_on = old is not None and old.state == STATE_ON
        if new.state == STATE_OFF and was_on:
            self.following.discard(entity_id)
            self.manual.discard(entity_id)
            self.on_update()
        elif new.state == STATE_ON and not was_on and entity_id not in self.following:
            self.following.add(entity_id)
            self.manual.discard(entity_id)
            await self._async_pause_adaptive({entity_id})
            await self._async_apply({entity_id}, JOIN_TRANSITION, session)
        elif (
            new.state == STATE_ON
            and was_on
            and entity_id in self.following
            and self._changed_by_hand(entity_id, new)
        ):
            # von Hand verstellt: diese Lampe bis zum Ende in Ruhe lassen
            self.following.discard(entity_id)
            self.manual.add(entity_id)
            self._fire("manual_control", entity_id=entity_id)
            self.on_update()

    def _changed_by_hand(self, entity_id: str, new: State) -> bool:
        """Weicht die Lampe deutlich von dem ab, was zuletzt gesendet wurde?"""
        context = new.context
        if context.id in self._contexts or context.parent_id in self._contexts:
            return False
        if (sent := self._sent.get(entity_id)) is None:
            return False
        before, current = sent
        attrs = new.attributes
        levels = [p[ATTR_BRIGHTNESS] for p in sent if ATTR_BRIGHTNESS in p]
        if (level := attrs.get(ATTR_BRIGHTNESS)) is not None and levels:
            low, high = min(levels), max(levels)
            if not low - BRIGHTNESS_TOLERANCE <= level <= high + BRIGHTNESS_TOLERANCE:
                return True
        mode = attrs.get(ATTR_COLOR_MODE)
        if (ATTR_RGB_COLOR in current or ATTR_XY_COLOR in current) and mode == ColorMode.COLOR_TEMP:
            return True
        if ATTR_COLOR_TEMP_KELVIN in current and mode in COLOR_MODES:
            return True
        hs = attrs.get(ATTR_HS_COLOR)
        hues = [
            color_RGB_to_hsv(*p[ATTR_RGB_COLOR])[0] for p in sent if ATTR_RGB_COLOR in p
        ] + [color_xy_to_hs(*p[ATTR_XY_COLOR])[0] for p in sent if ATTR_XY_COLOR in p]
        if hs and hs[1] > 30 and hues and mode in COLOR_MODES:
            low, high = min(hues), max(hues)
            if not low <= hs[0] <= high and min(
                _hue_distance(hs[0], hue) for hue in hues
            ) > HUE_TOLERANCE:
                return True
        return False

    async def _async_tick(self, _now: datetime) -> None:
        active, now = self._active, dt_util.utcnow()
        if active is not None and now >= active.ends:
            await self._async_finish(active)
            return
        session = self.session
        if session is None:
            # nicht mehr aktiv (z. B. freier Tag): loslassen und neu planen
            self._cancel_timer()
            self._release()
            if self.enabled:
                self._plan()
            self.on_update()
            return
        key = (session.start, session.kind)
        if now >= session.end and self._woke != key:
            self._woke = key
            if session.kind == KIND_MORNING:
                self._fire("wake_up")
        lights = {e for e in self.following if self._is_on(e)}
        await self._async_apply(lights, session.step.total_seconds(), session)

    async def _async_finish(self, session: Session) -> None:
        """Ende: Tageslicht setzen, ausschalten oder abends so lassen."""
        self._cancel_timer()
        key = (session.start, session.kind)
        if self._woke != key and session.kind == KIND_MORNING:
            self._woke = key
            self._fire("wake_up")
        lights = {e for e in self.following if self._is_on(e)}
        if session.kind == KIND_EVENING:
            if self.options[CONF_EVENING_OFF]:
                await self._async_call(
                    SERVICE_TURN_OFF, sorted(lights), {ATTR_TRANSITION: 5}
                )
            self._fire("sunset_finished")
        elif self.options[CONF_OFF_AT_END]:
            await self._async_call(SERVICE_TURN_OFF, sorted(lights), {ATTR_TRANSITION: 5})
        else:
            await self._async_apply(lights, JOIN_TRANSITION, session, final=True)
            await self._async_hand_over(lights)
        if session.kind == KIND_MORNING:
            self._fire("sunrise_finished")
        self._release()
        if self.enabled:
            self._plan()
        else:
            self.async_shutdown()
        self.on_update()

    def _is_on(self, entity_id: str) -> bool:
        state = self.hass.states.get(entity_id)
        return state is not None and state.state == STATE_ON

    # ---- Farben ------------------------------------------------------------

    def _sun_look(self, height: float, entity_id: str | None) -> Look:
        """Farbe einer Lampe je nach Platz in der Liste (erste = bei der Sonne)."""
        sun = look_at(height)
        count = len(self.lights)
        if entity_id is None or count < 2 or entity_id not in self.lights:
            return sun
        distance = self.lights.index(entity_id) / (count - 1)
        gradient = self.options[CONF_GRADIENT]
        if gradient in (GRADIENT_NATURAL, GRADIENT_SKY):
            return look_in_room(height, distance, sky=gradient == GRADIENT_SKY)
        # Fester Versatz: nur die Farbe, die Helligkeit bleibt die der Sonne
        color = look_at(height + GRADIENTS[gradient] * (0.5 - distance))
        return replace(color, brightness_pct=sun.brightness_pct)

    def _current_look(
        self, session: Session, entity_id: str | None = None, *, final: bool = False
    ) -> Look:
        """Sonnenfarbe, morgens danach weich zum Tageslicht."""
        now = dt_util.utcnow()
        self.elevation = session.elevation(now, self._observer)
        if self._scene(session) is not None and not session.real_sun:
            # Szene mit fester Dauer: hoch- bzw. herunterdimmen wie das Tageslicht
            look = look_at(self.elevation)  # Helligkeit wie das echte Tageslicht
            if session.kind != KIND_EVENING:
                return look_at(END_ELEVATION) if now >= session.end or final else self._morning_min(look)
        else:
            look = self._sun_look(self.elevation, entity_id)
        if session.kind == KIND_EVENING:
            low = self.options[CONF_EVENING_MIN]
            return replace(look, brightness_pct=low + (100 - low) * look.brightness_pct / 100)
        if now < session.end and not final:
            return self._morning_min(
                self._toward_adaptive(self._sun_look(self.elevation, entity_id), self.elevation)
            )
        if self._scene(session) is not None:
            return look_at(END_ELEVATION)
        sun = self._toward_adaptive(self._sun_look(END_ELEVATION, entity_id), END_ELEVATION)
        day_kelvin, day_rgb, day_pct = self._day_target()
        fade = session.fade.total_seconds()
        part = 1.0 if final or not fade else min(1, (now - session.end).total_seconds() / fade)
        rgb = tuple(round(a + (b - a) * part) for a, b in zip(sun.rgb, day_rgb))
        xy = None
        if sun.xy is not None:
            target = self._adaptive_xy() or color_RGB_to_xy(*day_rgb)
            xy = tuple(round(a + (b - a) * part, 4) for a, b in zip(sun.xy, target))
        return Look(
            rgb,
            100 + (day_pct - 100) * part,
            round(sun.kelvin + (day_kelvin - sun.kelvin) * part),
            xy,
        )

    def _morning_min(self, look: Look) -> Look:
        """Sonnenaufgang beginnt bei der Mindesthelligkeit statt fast dunkel."""
        low = float(self.options.get(CONF_MORNING_MIN, 1))
        if low <= 1:
            return look
        return replace(look, brightness_pct=low + (100 - low) * look.brightness_pct / 100)

    def _toward_adaptive(self, look: Look, elevation: float) -> Look:
        """Ab Sonnenaufgang Farbe schrittweise in die von Adaptive Lighting überführen."""
        if self._adaptive() is None or elevation <= BLEND_FROM_ELEVATION:
            return look
        kelvin, rgb, _ = self._day_target()
        part = min(1.0, (elevation - BLEND_FROM_ELEVATION) / (END_ELEVATION - BLEND_FROM_ELEVATION))
        part = part * part * (3 - 2 * part)  # weich ein- und auslaufend
        # Übergang im xy-Farbraum: bleibt auf der Linie der Sonnenfarben, kein Pastell/Lachs
        start = color_RGB_to_xy(*look.rgb)
        target = self._adaptive_xy() or color_RGB_to_xy(*rgb)
        xy = (
            round(start[0] + (target[0] - start[0]) * part, 4),
            round(start[1] + (target[1] - start[1]) * part, 4),
        )
        return Look(
            tuple(round(a + (b - a) * part) for a, b in zip(look.rgb, rgb)),
            look.brightness_pct,
            round(look.kelvin + (kelvin - look.kelvin) * part),
            xy,
        )

    def _adaptive_xy(self) -> tuple[float, float] | None:
        """Genaue Farbe von Adaptive Lighting als CIE xy."""
        if (state := self._adaptive()) is None:
            return None
        if (xy := state.attributes.get("xy_color")) and len(xy) == 2:
            return float(xy[0]), float(xy[1])
        return None

    def _adaptive(self) -> State | None:
        """Schalter von Adaptive Lighting, wenn eingetragen und eingeschaltet."""
        entity_id = self.options.get(CONF_ADAPTIVE_LIGHTING)
        state = self.hass.states.get(entity_id) if entity_id else None
        return state if state is not None and state.state == STATE_ON else None

    def _day_target(self) -> tuple[int, tuple[int, int, int], float]:
        """Ziel nach dem Aufgang: Werte von Adaptive Lighting oder festes Tageslicht."""
        kelvin = self.options[CONF_DAY_KELVIN]
        if self.options.get(CONF_ADAPTIVE_LIGHTING) and self._adaptive() is None:
            # Übergabe eingetragen, Adaptive Lighting aber aus: warm bleiben statt kaltem Tageslicht
            sun = look_at(END_ELEVATION)
            return sun.kelvin, sun.rgb, 100.0
        if (state := self._adaptive()) is not None:
            attrs = state.attributes
            kelvin = int(attrs.get("color_temp_kelvin") or kelvin)
            rgb = attrs.get("rgb_color") or color_temperature_to_rgb(kelvin)
            pct = float(attrs.get("brightness_pct") or 100)
            return kelvin, tuple(int(v) for v in rgb), pct
        return kelvin, color_temperature_to_rgb(kelvin), 100.0

    async def _async_adaptive_call(self, service: str, data: dict[str, Any]) -> None:
        if (state := self._adaptive()) is None:
            return
        context = Context()
        self._contexts.append(context.id)
        try:
            await self.hass.services.async_call(
                AL_DOMAIN,
                service,
                {ATTR_ENTITY_ID: state.entity_id, **data},
                blocking=True,
                context=context,
            )
        except Exception:  # noqa: BLE001 - ohne Adaptive Lighting weiter wie gewohnt
            _LOGGER.warning("Adaptive Lighting: %s fehlgeschlagen", service, exc_info=True)

    async def _async_pause_adaptive(self, lights: set[str]) -> None:
        """Adaptive Lighting lässt diese Lampen in Ruhe, solange wir sie führen."""
        if lights:
            await self._async_adaptive_call(
                "set_manual_control", {"lights": sorted(lights), "manual_control": True}
            )

    async def _async_hand_over(self, lights: set[str]) -> None:
        """Am Ende: Adaptive Lighting übernimmt die Lampen wieder nahtlos."""
        if not lights:
            return
        await self._async_adaptive_call(
            "set_manual_control", {"lights": sorted(lights), "manual_control": False}
        )
        await self._async_adaptive_call(
            "apply", {"lights": sorted(lights), "transition": JOIN_TRANSITION}
        )

    async def async_set_live(self, options: dict[str, Any]) -> None:
        """Start oder Darstellung ohne Neustart wechseln."""
        plan_keys = (CONF_MODE, CONF_MORNING, CONF_EVENING)
        if any(options[key] != self.options[key] for key in plan_keys):
            for key in plan_keys:
                self.options[key] = options[key]
            if self.enabled:
                # neuer Plan: laufenden Ablauf beenden und gleich neu einsteigen
                self._cancel_timer()
                self._release()
                await self._async_resume(turn_on=False)
            self.on_update()
        await self.async_set_style(options[CONF_STYLE], options[CONF_EVENING_STYLE])

    async def async_set_style(self, morning: str, evening: str) -> None:
        """Darstellung wechseln, ein laufender Ablauf übernimmt sie sofort."""
        if (self.options[CONF_STYLE], self.options[CONF_EVENING_STYLE]) == (
            morning,
            evening,
        ):
            return
        self.options[CONF_STYLE] = morning
        self.options[CONF_EVENING_STYLE] = evening
        self._sent.clear()
        if (session := self.session) is not None:
            lights = {e for e in self.following if self._is_on(e)}
            await self._async_apply(lights, JOIN_TRANSITION, session)
        self.on_update()

    def _scene(self, session: Session) -> str | None:
        """Hue-Szene für diesen Ablauf, oder None für die eigenen Farben."""
        morning = self.options.get(CONF_MORNING_SCENE)
        if session.kind == KIND_EVENING:
            if self.options[CONF_EVENING_STYLE] != STYLE_HUE_SCENE:
                return None
            return self.options.get(CONF_EVENING_SCENE) or morning
        if self.options[CONF_STYLE] != STYLE_HUE_SCENE:
            return None
        return morning

    def _brightness(self, look: Look) -> int:
        pct = look.brightness_pct * self.options[CONF_MAX_BRIGHTNESS] / 100
        return max(1, round(pct * 2.55))

    def _payload(self, state: State, look: Look, *, final: bool) -> dict[str, Any]:
        """Befehl passend zu dem, was die Lampe kann."""
        modes = set(state.attributes.get(ATTR_SUPPORTED_COLOR_MODES) or ())
        data: dict[str, Any] = {}
        if modes - {ColorMode.ONOFF, ColorMode.UNKNOWN}:
            data[ATTR_BRIGHTNESS] = self._brightness(look)
        has_white = ColorMode.COLOR_TEMP in modes
        if modes & COLOR_MODES and not (final and has_white):
            if look.xy is not None and ColorMode.XY in modes:
                data[ATTR_XY_COLOR] = look.xy
            else:
                data[ATTR_RGB_COLOR] = look.rgb
        elif has_white:
            low = state.attributes.get(ATTR_MIN_COLOR_TEMP_KELVIN) or 2000
            high = state.attributes.get(ATTR_MAX_COLOR_TEMP_KELVIN) or 6500
            data[ATTR_COLOR_TEMP_KELVIN] = min(max(look.kelvin, low), high)
        return data

    async def _async_apply(
        self,
        lights: set[str],
        transition: float,
        session: Session,
        *,
        final: bool = False,
    ) -> None:
        async with self._lock:
            if self.session is not session and not final:
                return
            self.look = self._current_look(session, final=final)
            if (scene := self._scene(session)) is not None:
                await self._async_apply_scene(scene, lights, transition, final=final)
                return
            groups: dict[tuple, list[str]] = defaultdict(list)
            for entity_id in sorted(lights & self.following):
                if state := self.hass.states.get(entity_id):
                    look = self._current_look(session, entity_id, final=final)
                    payload = self._payload(state, look, final=final)
                    previous = self._sent.get(entity_id, (payload, payload))[1]
                    self._sent[entity_id] = (previous, payload)
                    groups[tuple(payload.items())].append(entity_id)
            # gleichzeitig senden, damit die Lampen nicht nacheinander umschalten
            await asyncio.gather(
                *(
                    self._async_call(
                        SERVICE_TURN_ON,
                        entity_ids,
                        {**dict(payload), ATTR_TRANSITION: transition},
                    )
                    for payload, entity_ids in groups.items()
                )
            )
        self.on_update()

    async def _async_apply_scene(
        self, scene: str, lights: set[str], transition: float, *, final: bool
    ) -> None:
        """Hue-Szene mit der Helligkeit der Sonne aufrufen, die Bridge blendet über."""
        assert self.look is not None
        targets = lights & self.following
        if not targets:
            return
        level = self._brightness(self.look)
        for entity_id in targets:
            # für die Erkennung von Handänderungen: nur die Helligkeit zählt
            payload = {ATTR_BRIGHTNESS: level}
            previous = self._sent.get(entity_id, (payload, payload))[1]
            self._sent[entity_id] = (previous, payload)
        await self._async_call(
            "activate_scene",
            [scene],
            {ATTR_BRIGHTNESS: level, ATTR_TRANSITION: min(transition, 3600)},
            domain="hue",
        )

    async def _async_call(
        self,
        service: str,
        entity_ids: list[str],
        data: dict[str, Any],
        *,
        domain: str = LIGHT_DOMAIN,
    ) -> None:
        if not entity_ids:
            return
        context = Context()
        self._contexts.append(context.id)
        try:
            await self.hass.services.async_call(
                domain,
                service,
                {ATTR_ENTITY_ID: entity_ids, **data},
                blocking=True,
                context=context,
            )
        except Exception:  # noqa: BLE001 - eine defekte Lampe darf den Ablauf nicht stoppen
            _LOGGER.warning("Konnte %s nicht steuern", entity_ids, exc_info=True)


def _hue_distance(first: float, second: float) -> float:
    """Abstand zweier Farbtöne auf dem Farbkreis."""
    diff = abs(first - second) % 360
    return min(diff, 360 - diff)
