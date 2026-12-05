"""SmartThings units and binary semantics, aligned with the core integration."""
import math

UNITS = {"C": "°C", "F": "°F", "K": "K", "°C": "°C", "°F": "°F", "%": "%",
         "W": "W", "kW": "kW", "Wh": "Wh", "kWh": "kWh", "A": "A", "V": "V", "lx": "lx",
         "dBm": "dBm", "ppm": "ppm", "ppb": "ppb", "ug/m3": "µg/m³", "μg/m³": "µg/m³",
         "µg/m³": "µg/m³", "m3": "m³", "m³": "m³", "L": "L", "l": "L",
         "h": "h", "min": "min", "s": "s", "Hz": "Hz", "Pa": "Pa", "kPa": "kPa",
         "bar": "bar", "kg": "kg", "g": "g"}

BINARY = {
    ("contactSensor", "contact"): ("door", {"open"}, {"closed"}),
    ("motionSensor", "motion"): ("motion", {"active"}, {"inactive"}),
    ("presenceSensor", "presence"): ("presence", {"present"}, {"not present"}),
    ("accelerationSensor", "acceleration"): ("moving", {"active"}, {"inactive"}),
    ("waterSensor", "water"): ("moisture", {"wet"}, {"dry"}),
    ("smokeDetector", "smoke"): ("smoke", {"detected"}, {"clear"}),
    ("carbonMonoxideDetector", "carbonMonoxide"): ("carbon_monoxide", {"detected"}, {"clear"}),
    ("tamperAlert", "tamper"): ("tamper", {"detected"}, {"clear"}),
    ("soundSensor", "sound"): ("sound", {"detected"}, {"not detected"}),
    ("switch", "switch"): ("power", {"on"}, {"off"}),
    ("filterStatus", "filterStatus"): ("problem", {"replace"}, {"normal"}),
    ("custom.waterFilter", "waterFilterStatus"): ("problem", {"replace"}, {"normal"}),
    ("batteryChargingState", "batteryChargingState"): ("battery_charging", {"charging"}, {"discharging", "full"}),
}


def finite_number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (ValueError, TypeError):
        return None


def native_unit(row):
    return UNITS.get(row.get("unit"))


def binary_attribute(row):
    return (row["cap"], row["name"]) in BINARY or isinstance(row.get("raw_value"), bool)
