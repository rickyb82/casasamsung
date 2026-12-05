"""Derive controls only where a declared command has an unambiguous state."""
from dataclasses import dataclass

from .entity import SamsungEntity, command_available, find_attribute, metadata_attribute, raw_value, sensitive_attribute
from .mapping import finite_number

ON_VALUES = {"on", "enabled", "active", "true"}
OFF_VALUES = {"off", "disabled", "inactive", "false"}
SUPPORTED_OPTIONS = {("airConditionerMode", "airConditionerMode"): "supportedAcModes",
                     ("airConditionerFanMode", "fanMode"): "supportedAcFanModes",
                     ("fanOscillationMode", "fanOscillationMode"): "supportedFanOscillationModes",
                     ("thermostatMode", "thermostatMode"): "supportedThermostatModes"}


@dataclass(frozen=True)
class Control:
    platform: str
    part: str
    capability: str
    attribute: str
    command_id: str
    options: tuple = ()
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None
    integer: bool = False
    on_value: object = None
    off_value: object = None
    off_command_id: str | None = None
    schema: dict | None = None


def capability_definition(coordinator, device_id, part, capability):
    definition = coordinator.definitions.get(device_id, {})
    for component in definition.get("components") or []:
        if component["id"] == part:
            for cap in component.get("capabilities") or []:
                if cap["id"] == capability:
                    return definition.get("capabilities", {}).get(capability + "/" + str(cap["version"]), {})
    return {}


def concrete_schema(schema, definition):
    seen = set()
    while isinstance(schema, dict) and "$ref" in schema:
        ref = schema["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/") or ref in seen:
            return {}
        seen.add(ref)
        target = definition
        for key in ref[2:].split("/"):
            if not isinstance(target, dict):
                return {}
            target = target.get(key.replace("~1", "/").replace("~0", "~"))
        if not isinstance(target, dict):
            return {}
        schema = {**target, **{key: value for key, value in schema.items() if key != "$ref"}}
    return schema if isinstance(schema, dict) else {}


def numeric_range(device, row, schema):
    limits = raw_value(find_attribute(device, row["part"], row["cap"], row["name"] + "Range"))
    limits = limits if isinstance(limits, dict) else {}
    minimum = finite_number(limits.get("minimum", schema.get("minimum")))
    maximum = finite_number(limits.get("maximum", schema.get("maximum")))
    if row["cap"] == "thermostatCoolingSetpoint":
        lower = raw_value(find_attribute(device, row["part"], "custom.thermostatSetpointControl", "minimumSetpoint"))
        upper = raw_value(find_attribute(device, row["part"], "custom.thermostatSetpointControl", "maximumSetpoint"))
        if "minimum" not in limits and finite_number(lower) is not None:
            minimum = finite_number(lower)
        if "maximum" not in limits and finite_number(upper) is not None:
            maximum = finite_number(upper)
    if minimum is None or maximum is None or minimum > maximum:
        return None
    step = finite_number(limits.get("step", schema.get("multipleOf")))
    if step is not None and step <= 0:
        step = None
    return minimum, maximum, step


def controls(coordinator, device_id, device):
    commands = [command for command in coordinator.commands.get(device_id, []) if command_available(device, command)]
    result = []
    consumed = set()
    groups = {(row["part"], row["cap"]) for row in device.get("attributes", [])}
    for part, capability in groups:
        rows = [row for row in device.get("attributes", []) if row["part"] == part and row["cap"] == capability]
        declared = [command for command in commands if command["part"] == part and command["capability"] == capability]
        on = next((command for command in declared if command["name"] == "on" and not command.get("arguments")), None)
        off = next((command for command in declared if command["name"] == "off" and not command.get("arguments")), None)
        operational = [row for row in rows if not metadata_attribute(row)]
        if on and off and len(operational) == 1:
            row = operational[0]
            value = raw_value(row)
            if value in ("on", "off"):
                result.append(Control("switch", part, capability, row["name"], on["id"],
                                      on_value="on", off_value="off", off_command_id=off["id"]))
                consumed.update((on["id"], off["id"]))
        definition = capability_definition(coordinator, device_id, part, capability)
        for command in declared:
            arguments = command.get("arguments") or []
            if len(arguments) != 1 or not command["name"].startswith("set"):
                continue
            candidates = [row for row in rows if command["name"][3:].lower() == row["name"].lower()]
            if len(candidates) != 1:
                continue
            row = candidates[0]
            if sensitive_attribute(row):
                continue
            schema = concrete_schema(arguments[0].get("schema", {}), definition)
            attr = definition.get("attributes", {}).get(row["name"], {}).get("schema", {})
            attr = concrete_schema(attr, definition)
            attr = concrete_schema(attr.get("properties", {}).get("value", attr), definition)
            options = schema.get("enum") or attr.get("enum")
            supported_name = SUPPORTED_OPTIONS.get((capability, row["name"]))
            if supported_name:
                supported = raw_value(find_attribute(device, part, capability, supported_name))
                if isinstance(supported, list) and supported:
                    options = [value for value in options if value in supported] if isinstance(options, list) else supported
            if schema.get("type") == "boolean":
                result.append(Control("switch", part, capability, row["name"], command["id"],
                                      on_value=True, off_value=False))
            elif isinstance(options, list) and options and all(isinstance(value, str) for value in options):
                active = [value for value in options if value in ON_VALUES]
                inactive = [value for value in options if value in OFF_VALUES]
                if len(options) == 2 and len(active) == len(inactive) == 1:
                    result.append(Control("switch", part, capability, row["name"], command["id"],
                                          on_value=active[0], off_value=inactive[0]))
                else:
                    result.append(Control("select", part, capability, row["name"], command["id"], options=tuple(options)))
            elif schema.get("type") in ("number", "integer"):
                limits = numeric_range(device, row, schema)
                if limits:
                    minimum, maximum, step = limits
                    integer = schema["type"] == "integer"
                    result.append(Control("number", part, capability, row["name"], command["id"],
                                          minimum=minimum, maximum=maximum, step=1 if integer else step, integer=integer, schema=schema))
    for command in commands:
        if command["id"] not in consumed and not command.get("arguments"):
            result.append(Control("button", command["part"], command["capability"], command["id"].rsplit("/", 1)[-1], command["id"]))
    return result


class SamsungControlEntity(SamsungEntity):
    def __init__(self, coordinator, device_id, control, *, attribute=None, name=None):
        super().__init__(coordinator, device_id, control.part, control.capability,
                         attribute or control.attribute, name=name)
        self.control = control

    @property
    def available(self):
        command = next((row for row in self.catalog if row["id"] == self.control.command_id), None)
        return super().available and command is not None and command_available(self.room, command)
