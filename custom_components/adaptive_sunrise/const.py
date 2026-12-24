"""Konstanten."""

from datetime import timedelta

DOMAIN = "adaptive_sunrise"

CONF_LIGHTS = "lights"
CONF_EARLIEST = "earliest"
CONF_WEEKDAYS = "weekdays"
CONF_AUTO_ON = "auto_on"
CONF_OVERRIDE = "override"
CONF_MAX_BRIGHTNESS = "max_brightness"
CONF_DAY_KELVIN = "day_kelvin"
CONF_FADE_MINUTES = "fade_minutes"
CONF_OFF_AT_END = "off_at_end"
CONF_GRADIENT = "gradient"
CONF_MODE = "mode"
CONF_ALARM_TIME = "alarm_time"
CONF_ALARM_ENTITY = "alarm_entity"
CONF_WAKE_MINUTES = "wake_minutes"

MODE_DAWN = "dawn"
MODE_ALARM = "alarm"  # Wecker vom iPhone (Entität „Nächster Wecker“)
MODE_ALARM_DAILY = "alarm_daily"  # eine eigene Weckzeit für jeden Tag
MODES = [MODE_DAWN, MODE_ALARM, MODE_ALARM_DAILY]
DEFAULT_WAKE_TIME = "07:00:00"

CONF_MORNING = "morning"
CONF_ADAPTIVE_LIGHTING = "adaptive_lighting"
AL_DOMAIN = "adaptive_lighting"
CONF_EVENING = "evening"
CONF_EVENING_MIN = "evening_min_brightness"
CONF_MORNING_MIN = "morning_min_brightness"
CONF_DAY_ENTITY = "day_entity"
CONF_STYLE = "style"  # morgens (Sonnenaufgang, Simulation, Schlummern)
CONF_EVENING_STYLE = "evening_style"
CONF_EVENING_TIME = "evening_time"
CONF_EVENING_MINUTES = "evening_minutes"
CONF_EVENING_OFF = "evening_off"
CONF_MORNING_SCENE = "morning_scene"
CONF_EVENING_SCENE = "evening_scene"

# Darstellung: eigene Sonnenfarben oder eine Hue-Szene, die hoch- und herunterdimmt
STYLE_COLORS = "colors"
STYLE_HUE_SCENE = "hue_scene"
STYLES = [STYLE_COLORS, STYLE_HUE_SCENE]

# Diese Einstellungen wechseln ohne Neustart der Integration
LIVE_KEYS = (CONF_STYLE, CONF_EVENING_STYLE, CONF_MODE, CONF_MORNING, CONF_EVENING)

# Arten eines Ablaufs
KIND_MORNING = "morning"
KIND_EVENING = "evening"

# Ereignisse der Ereignis-Entität
EVENT_TYPES = [
    "sunrise_started",
    "wake_up",
    "sunrise_finished",
    "sunset_started",
    "sunset_finished",
    "skipped",
    "manual_control",
]


# Erkennung von Änderungen von Hand
BRIGHTNESS_TOLERANCE = 20
HUE_TOLERANCE = 25.0

# Farbabstand zwischen erster und letzter Lampe, in Grad Sonnenhöhe
GRADIENT_NATURAL = "natural"
GRADIENT_SKY = "sky"
GRADIENTS = {"off": 0.0, "light": 2.0, "medium": 4.0, "strong": 6.0}

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

DEFAULTS = {
    CONF_EARLIEST: "06:00:00",
    CONF_WEEKDAYS: WEEKDAYS,
    CONF_AUTO_ON: True,
    CONF_OVERRIDE: True,
    CONF_MAX_BRIGHTNESS: 100,
    CONF_DAY_KELVIN: 5000,
    CONF_FADE_MINUTES: 5,
    CONF_OFF_AT_END: False,
    CONF_GRADIENT: GRADIENT_NATURAL,
    CONF_MODE: MODE_DAWN,
    CONF_ALARM_TIME: "07:30:00",
    CONF_WAKE_MINUTES: 30,
    CONF_MORNING: True,
    CONF_EVENING: False,
    CONF_EVENING_MIN: 30,
    CONF_MORNING_MIN: 1,
    CONF_STYLE: STYLE_COLORS,
    CONF_EVENING_STYLE: STYLE_COLORS,
    CONF_EVENING_MINUTES: 30,
    CONF_EVENING_OFF: False,
}

# Schrittweite, nur während des Sonnenaufgangs aktiv
INTERVAL = timedelta(seconds=30)
JOIN_TRANSITION = 2
