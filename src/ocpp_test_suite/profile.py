"""The ``ocpp-test.yaml`` profile: station identity, tokens, ids, timeouts and trigger hooks."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

from ocpp_test_suite.adapters import SetupError

#: The token types OCPP 2.0.1 allows in an ``idToken`` (``IdTokenEnumType``). OCPP 2.1 takes any
#: string of up to 20 characters, but the same names work there.
ID_TOKEN_TYPES = (
    "Central",
    "eMAID",
    "ISO14443",
    "ISO15693",
    "KeyCode",
    "Local",
    "MacAddress",
    "NoAuthorization",
)

#: The optional parts of OCPP 2.0.1 and 2.1 a profile can say its CSMS has, under ``features``.
FEATURES = (
    "external_limits",
    "ev_schedules",
    "contract_tokens",
    "total_cost",
    "payment_terminal",
    "der_control",
    "battery_swap",
)

_DEFAULT_STATION = {"vendor": "OpenOCPPTest", "model": "VirtualCP", "serial": "OTS-0001"}

#: The only keys ``station`` accepts: a typo there would otherwise go unnoticed. ``id_tokens``
#: is a free dictionary of named tokens, so custom scenarios can use ``{{id_token.<name>}}``.
NESTED_KEYS = {"station": tuple(_DEFAULT_STATION)}


@dataclass(frozen=True)
class Profile:
    station: dict[str, str] = field(default_factory=lambda: dict(_DEFAULT_STATION))
    id_tokens: dict[str, str] = field(default_factory=dict)
    connector_id: int = 1
    evse_id: int = 1
    expected_boot_status: str = "Accepted"
    default_timeout: float = 5.0
    hooks: dict[str, str] = field(default_factory=dict)
    hooks_timeout: float = 30.0
    security_profile: int = 0
    #: The ``type`` of every ``idToken`` the OCPP 2.0.1 scenarios send (2.0.1 and 2.1).
    id_token_type: str = "ISO14443"
    #: A second EVSE the CSMS accepts beside ``evse_id``; scenarios that need two require it.
    second_evse_id: int | None = None
    #: Which of :data:`FEATURES` the CSMS implements.
    features: tuple[str, ...] = ()

    def context(self) -> dict[str, Any]:
        """Names a scenario can use in ``{{...}}`` placeholders.

        ``station``, ``id_token`` (also ``id_tokens``), ``connector_id`` and ``evse_id`` are
        available at the top level, and everything except the hooks under ``profile``. An unset
        ``second_evse_id`` is left out, so a placeholder that names it is unresolved.
        """
        public = {f.name: getattr(self, f.name) for f in fields(self) if f.name not in ("hooks",)}
        if self.second_evse_id is None:
            del public["second_evse_id"]
        return {
            "profile": public,
            "station": self.station,
            "id_token": self.id_tokens,
            "id_tokens": self.id_tokens,
            "connector_id": self.connector_id,
            "evse_id": self.evse_id,
        }

    def has(self, requirement: str) -> bool:
        """Whether a ``requires`` key (``hooks.remote_start``, ``id_token.valid``,
        ``features.ev_schedules``) is set."""
        head, dot, name = requirement.partition(".")
        if head == "features":  # a list of names, not a dictionary to walk into
            return name in self.features if dot else bool(self.features)
        current: Any = {
            "station": self.station,
            "id_token": self.id_tokens,
            "id_tokens": self.id_tokens,
            "hooks": self.hooks,
            "connector_id": self.connector_id,
            "evse_id": self.evse_id,
            "expected_boot_status": self.expected_boot_status,
            "default_timeout": self.default_timeout,
            "hooks_timeout": self.hooks_timeout,
            "security_profile": self.security_profile,
            "id_token_type": self.id_token_type,
            "second_evse_id": self.second_evse_id,
        }
        for part in requirement.split("."):
            if not isinstance(current, dict) or part not in current:
                return False
            current = current[part]
        return current is not None and current != "" and current != {}


KEYS = tuple(f.name for f in fields(Profile))


def _error(path: Path, message: str) -> SetupError:
    return SetupError(f"{path}: {message}")


def _string_map(path: Path, key: str, value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v for k, v in value.items()
    ):
        raise _error(path, f"'{key}' must map names to non-empty strings")
    allowed = NESTED_KEYS.get(key)
    unknown = [name for name in value if allowed is not None and name not in allowed]
    if unknown:
        raise _error(
            path,
            f"unknown key(s) {', '.join(unknown)} in '{key}'. Allowed keys: {', '.join(allowed)}",
        )
    return dict(value)


def _features(path: Path, value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(item in FEATURES for item in value):
        raise _error(
            path, f"'features' must be a list of these names: {', '.join(FEATURES)}; got {value!r}"
        )
    return tuple(dict.fromkeys(value))


def _number(path: Path, key: str, value: Any, *, integer: bool, minimum: float) -> Any:
    ok = isinstance(value, int) if integer else isinstance(value, int | float)
    if not ok or isinstance(value, bool) or not math.isfinite(value) or value < minimum:
        kind = "an integer" if integer else "a number"
        raise _error(path, f"'{key}' must be {kind} >= {minimum:g}")
    return value if integer else float(value)


def load_profile(path: Path | str | None) -> Profile:
    """Read a profile file; ``None`` gives the defaults. Problems are :class:`SetupError`."""
    if path is None:
        return Profile()
    path = Path(path)
    if not path.is_file():
        raise SetupError(f"Profile file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise _error(path, f"cannot read the profile: {exc}") from exc
    if raw is None:
        return Profile()
    if not isinstance(raw, dict):
        raise _error(path, "the profile must be a mapping of keys to values")
    unknown = sorted(str(k) for k in raw if k not in KEYS)
    if unknown:
        raise _error(path, f"unknown key(s) {', '.join(unknown)}. Allowed keys: {', '.join(KEYS)}")
    values: dict[str, Any] = {}
    for key, value in raw.items():
        if key in ("station", "id_tokens", "hooks"):
            values[key] = _string_map(path, key, value)
        elif key == "features":
            values[key] = _features(path, value)
        elif key in ("connector_id", "evse_id"):
            values[key] = _number(path, key, value, integer=True, minimum=0)
        elif key == "second_evse_id":
            values[key] = _number(path, key, value, integer=True, minimum=1)
        elif key == "security_profile":
            values[key] = _number(path, key, value, integer=True, minimum=0)
            if values[key] > 3:
                raise _error(path, "'security_profile' must be 0, 1, 2 or 3")
        elif key in ("default_timeout", "hooks_timeout"):
            values[key] = _number(path, key, value, integer=False, minimum=0.001)
        elif key == "id_token_type":
            if value not in ID_TOKEN_TYPES:
                raise _error(
                    path, f"'{key}' must be one of {', '.join(ID_TOKEN_TYPES)}, got {value!r}"
                )
            values[key] = value
        elif not isinstance(value, str) or not value:
            raise _error(path, f"'{key}' must be a non-empty string")
        else:
            values[key] = value
    if "station" in values:
        values["station"] = {**_DEFAULT_STATION, **values["station"]}
    profile = Profile(**values)
    if profile.second_evse_id == profile.evse_id:
        both = profile.evse_id
        raise _error(path, f"'second_evse_id' and 'evse_id' must differ, both are {both}")
    return profile
