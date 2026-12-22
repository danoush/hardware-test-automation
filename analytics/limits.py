"""Load and validate pass/fail limits from config/limits.toml.

load_limits handles TOML file I/O. attenuator_limits, filter_limits and
part_limits accept parsed config data, so callers and tests can also provide
their own dictionaries. part_limits finds a part in either section.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

LIMITS_PATH = Path(__file__).resolve().parents[1] / "config" / "limits.toml"


@dataclass(frozen=True)
class AttenuatorLimits:
    """Pass/fail limits for one attenuator.

    Attributes:
        nominal_db: The attenuation printed on the part, e.g. 3.0.
        tolerance_db: The allowed deviation either way, e.g. 0.1. Positive.
        band_hz: (low, high) in Hz, low < high: where the part is graded.
    """

    nominal_db: float
    tolerance_db: float
    band_hz: tuple[float, float]


@dataclass(frozen=True)
class FilterLimits:
    """Pass/fail limits for one low-pass filter.

    Attributes:
        passband_hz: (low, high) in Hz where the loss may be at most
            max_passband_loss_db.
        max_passband_loss_db: The most loss allowed in the passband. Positive.
        stopband_hz: (low, high) in Hz where the loss must be at least
            min_stopband_rejection_db. Starts at or above the passband's top.
        min_stopband_rejection_db: The least loss allowed in the stopband.
            Positive.
    """

    passband_hz: tuple[float, float]
    max_passband_loss_db: float
    stopband_hz: tuple[float, float]
    min_stopband_rejection_db: float


def load_limits(path: Path = LIMITS_PATH) -> dict:
    """Load and return TOML configuration from `path`.

    Defaults to the repository's config/limits.toml file. File-not-found and
    TOML parse errors are allowed to propagate to the caller.
    """
    with path.open("rb") as file:
        return tomllib.load(file)


def attenuator_limits(config: dict, part: str) -> AttenuatorLimits:
    """Return one attenuator's limits from a parsed limits file.

    `config` is what tomllib returns for config/limits.toml. Each attenuator
    is a table under [attenuators], named by the part:

        [attenuators.pad_3db]
        nominal_db = 3.0
        tolerance_db = 0.1          # where the number comes from
        band_hz = [50e3, 675e6]

    Other keys in the table (a description, say) are allowed and ignored.

    Args:
        config: The parsed limits file.
        part: The table name, e.g. "pad_3db".

    Returns:
        The part's limits, every number a float and band_hz a tuple.

    Raises:
        ValueError: if the part isn't in the file, one of the three keys is
            missing, tolerance_db isn't positive, or band_hz isn't a list of
            two numbers with low < high. The message names the part and the
            problem: whoever reads it is about to edit the file.
    """
    attenuators = config.get("attenuators")
    if not isinstance(attenuators, dict) or not attenuators:
        raise ValueError(f"{part} is not found: config has no attenuators.")
    if part not in attenuators:
        available = "\n".join(attenuators)
        raise ValueError(
            f"{part} is not found in part database. Please select from:\n{available}"
        )

    pad_data = attenuators[part]
    if not isinstance(pad_data, dict):
        raise ValueError(f"{part} must be a table.")

    for key in ("nominal_db", "tolerance_db", "band_hz"):
        if key not in pad_data:
            raise ValueError(f"{part} is missing {key}.")

    band_hz = pad_data["band_hz"]
    if not isinstance(band_hz, list) or len(band_hz) != 2:
        raise ValueError(f"{part} band_hz must contain exactly two numbers.")

    values = (pad_data["nominal_db"], pad_data["tolerance_db"], *band_hz)
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float))
        for value in values
    ):
        raise ValueError(f"{part} limits must be numbers.")

    nominal_db, tolerance_db, low_hz, high_hz = (float(value) for value in values)
    if not tolerance_db > 0:
        raise ValueError(f"{part} tolerance_db must be positive.")
    if not low_hz < high_hz:
        raise ValueError(f"{part} band_hz low edge must be less than high edge.")

    return AttenuatorLimits(
        nominal_db=nominal_db,
        tolerance_db=tolerance_db,
        band_hz=(low_hz, high_hz),
    )


def filter_limits(config: dict, part: str) -> FilterLimits:
    """Return one low-pass filter's limits from a parsed limits file.

    `config` is what tomllib returns for config/limits.toml. Each filter is
    a table under [filters], named by the part:

        [filters.vlf120]
        passband_hz = [50e3, 120e6]
        max_passband_loss_db = 1.0
        stopband_hz = [300e6, 900e6]
        min_stopband_rejection_db = 20.0

    Args:
        config: The parsed limits file.
        part: The table name, e.g. "vlf120".

    Returns:
        The filter's limits, every number a float and both bands tuples.

    Raises:
        ValueError: if the part isn't in the file, a key is missing, a band
            isn't a list of two numbers with low < high, a loss limit isn't
            positive, or the passband overlaps the stopband. The message
            names the part, and the band when there is one.
    """
    filters = config.get("filters")
    if not isinstance(filters, dict) or not filters:
        raise ValueError(f"{part} is not found: config has no filters.")
    if part not in filters:
        available = "\n".join(filters)
        raise ValueError(
            f"{part} is not found in part database. Please select from:\n{available}"
        )

    filter_data = filters[part]
    if not isinstance(filter_data, dict):
        raise ValueError(f"{part} must be a table.")

    for key in (
        "passband_hz",
        "max_passband_loss_db",
        "stopband_hz",
        "min_stopband_rejection_db",
    ):
        if key not in filter_data:
            raise ValueError(f"{part} is missing {key}.")

    passband_hz = filter_data["passband_hz"]
    max_passband_loss_db = filter_data["max_passband_loss_db"]
    stopband_hz = filter_data["stopband_hz"]
    min_stopband_rejection_db = filter_data["min_stopband_rejection_db"]
    for band_name, band in (
        ("passband_hz", passband_hz),
        ("stopband_hz", stopband_hz),
    ):
        if not isinstance(band, list) or len(band) != 2:
            raise ValueError(f"{part} {band_name} must contain exactly two numbers.")
    values = (
        passband_hz[0],
        passband_hz[1],
        max_passband_loss_db,
        stopband_hz[0],
        stopband_hz[1],
        min_stopband_rejection_db,
    )

    if any(
        isinstance(value, bool) or not isinstance(value, (int, float))
        for value in values
    ):
        raise ValueError(f"{part} limits must be numbers.")

    (
        passband_low_hz,
        passband_high_hz,
        max_passband_loss_db,
        stopband_low_hz,
        stopband_high_hz,
        min_stopband_rejection_db,
    ) = (float(value) for value in values)

    if not max_passband_loss_db > 0:
        raise ValueError(f"{part} max_passband_loss_db must be positive.")
    if not min_stopband_rejection_db > 0:
        raise ValueError(f"{part} min_stopband_rejection_db must be positive.")
    for band_name, band_low_hz, band_high_hz in (
        ("passband_hz", passband_low_hz, passband_high_hz),
        ("stopband_hz", stopband_low_hz, stopband_high_hz),
    ):
        if band_low_hz >= band_high_hz:
            raise ValueError(
                f"{part} {band_name} low edge must be less than high edge."
            )
    if passband_high_hz > stopband_low_hz:
        raise ValueError(
            f"{part} passband_hz must not overlap stopband_hz (edge contact is ok)."
        )

    passband_hz = (passband_low_hz, passband_high_hz)
    stopband_hz = (stopband_low_hz, stopband_high_hz)

    return FilterLimits(
        passband_hz=passband_hz,
        max_passband_loss_db=max_passband_loss_db,
        stopband_hz=stopband_hz,
        min_stopband_rejection_db=min_stopband_rejection_db,
    )


def part_limits(config: dict, part: str) -> AttenuatorLimits | FilterLimits:
    """Return one part's limits, whichever section of the limits file it's in.

    The scripts take a part name from the command line without knowing
    whether it's an attenuator or a filter. This finds out and hands the part
    to attenuator_limits() or filter_limits(), so every check those make
    still runs.

    Args:
        config: The parsed limits file.
        part: The table name, e.g. "thru" or "vlf120".

    Returns:
        AttenuatorLimits for a part under [attenuators], FilterLimits for one
        under [filters].

    Raises:
        ValueError: if the part is in neither section (the message lists
            every part, attenuators first, each section in file order); if
            it's in both, since grading it with one section's limits could
            pass a part the other would fail; if a section isn't a table; or
            if the part's own table is bad (that function's own message).
    """
    sections = {}
    for name in ("attenuators", "filters"):
        section = config.get(name, {})
        if not isinstance(section, dict):
            raise ValueError(f"[{name}] in the limits file must be a table of parts.")
        sections[name] = section
    attenuators = sections["attenuators"]
    filters = sections["filters"]

    if part in attenuators and part in filters:
        raise ValueError(f"{part} is in both attenuators and filters.")
    if part in attenuators:
        return attenuator_limits(config, part)
    if part in filters:
        return filter_limits(config, part)

    names = list(attenuators) + list(filters)
    if not names:
        raise ValueError(
            f"{part} is not found in part database: it has no attenuators or filters."
        )
    available = "\n".join(names)
    raise ValueError(
        f"{part} is not found in part database. Please select from:\n{available}"
    )
