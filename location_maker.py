from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from pprint import pprint
from typing import Dict, Iterator, List, Optional, Tuple


def expand_ranges(surfaces: str):
    out = []
    parts = [p.strip() for p in surfaces.split(",") if p.strip()]

    for part in parts:
        if "-" in part:
            a, b = part.split("-")
            a, b = int(a), int(b)
            out.extend(range(a, b + 1))
        else:
            out.append(int(part))

    return out


@dataclass(frozen=True)
class NamedSurfaceSet:
    """One Surface Sets CSV row identified only by its Name (column 2).

    :param name: Display / title name from the CSV.
    :param flaechen: Expanded Fläche numbers from column 3.
    """

    name: str
    flaechen: Tuple[int, ...]


def load_named_surface_sets(csv_path: str | Path) -> List[NamedSurfaceSet]:
    """Load Surface Sets CSV as name → Flächen (no location / set-number parsing).

    Rows with an empty Name or Surfaces column are skipped. Duplicate names keep
    the first occurrence's Flächen and append any later Flächen for the same name.
    """
    by_name: Dict[str, List[int]] = {}
    order: List[str] = []

    with open(csv_path, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f, delimiter=";")
        next(reader)
        next(reader)
        for row in reader:
            if len(row) < 3:
                continue
            name = row[1].strip()
            surfaces_no = row[2].strip()
            if not name or not surfaces_no:
                continue
            numbers = expand_ranges(surfaces_no)
            if name not in by_name:
                by_name[name] = []
                order.append(name)
            by_name[name].extend(numbers)

    return [
        NamedSurfaceSet(name=name, flaechen=tuple(by_name[name])) for name in order
    ]


def parse_name(name: str):
    marker = "Wandansicht"

    if marker not in name:
        return None, None

    left, right = name.split(marker, 1)
    location = left.strip()
    set_number = right.strip()

    return location, set_number


def parse_wandansicht_parts(name: str) -> Optional[Tuple[str, str]]:
    """Split ``XXX Wandansicht YY`` into location and position parts.

    :param name: Surface Sets CSV Name.
    :returns: ``(location, "Wandansicht YY")`` when both sides of the marker are
        non-empty, else ``None``.
    """
    location, set_number = parse_name(name)
    if not location or not set_number:
        return None
    return location, f"Wandansicht {set_number}"


def build_dictionaries(csv_path: str):
    """Parse Surface Sets CSV into location → set number → Fläche list.

    Also stores the original Name (column 2) under ``_names[(location, set)]``.
    """
    result = {}
    names = {}

    with open(csv_path, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f, delimiter=";")

        next(reader)
        next(reader)

        for row in reader:
            if len(row) < 3:
                continue

            name = row[1].strip()
            surfaces_no = row[2].strip()

            if not name or not surfaces_no:
                continue

            location, set_number = parse_name(name)
            if not location or not set_number:
                continue

            numbers = expand_ranges(surfaces_no)

            result.setdefault(location, {})
            result[location].setdefault(set_number, [])
            result[location][set_number].extend(numbers)
            # Prefer the first Name seen for a given location/set.
            names.setdefault((location, set_number), name)

    return result, names


def get_outer_numbers(csv_path: str):
    outer_numbers = set()

    with open(csv_path, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f, delimiter=";")

        next(reader)
        next(reader)

        for row in reader:
            if not row:
                continue

            val = row[0].strip()
            if val.isdigit():
                outer_numbers.add(int(val))

    return outer_numbers


def split_outer_inner(data, outer_numbers, names=None):
    """Split each set's Flächen into inner/outer and attach the CSV Name."""
    names = names or {}
    for location in data:
        for set_num in data[location]:
            numbers = data[location][set_num]

            outer = [n for n in numbers if n in outer_numbers]
            inner = [n for n in numbers if n not in outer_numbers]

            data[location][set_num] = {
                "outer": outer,
                "inner": inner,
                "name": names.get(
                    (location, set_num),
                    f"{location} Wandansicht {set_num}".strip(),
                ),
            }

    return data


@dataclass(frozen=True)
class SurfaceMeta:
    location: str
    set_number: int
    inner_outer: str  # "Inner" or "Outer"


def parse_set_number(set_key: str) -> int:
    return int(set_key.strip())


def load_final_data(
    surface_sets_csv: str | Path,
    outer_surfaces_csv: str | Path,
) -> Dict[str, Dict[str, Dict[str, object]]]:
    """Location → set number → ``{inner: [...], outer: [...], name: str}``."""
    data, names = build_dictionaries(str(surface_sets_csv))
    outer_numbers = get_outer_numbers(str(outer_surfaces_csv))
    return split_outer_inner(data, outer_numbers, names)


def iter_location_set_pairs(
    final_data: Dict[str, Dict[str, Dict[str, List[int]]]],
) -> Iterator[Tuple[str, str]]:
    """Yield ``(location, set_number)`` for every entry in ``final_data``."""
    for location in sorted(final_data):
        for set_number in sorted(final_data[location]):
            yield location, set_number


def all_location_set_pairs(
    final_data: Dict[str, Dict[str, Dict[str, List[int]]]],
) -> List[Tuple[str, str]]:
    return list(iter_location_set_pairs(final_data))


def build_surface_lookup(
    final_data: Dict[str, Dict[str, Dict[str, List[int]]]],
) -> Dict[int, SurfaceMeta]:
    """Map each Fläche number to plan location, surface-set number, and inner/outer role."""
    lookup: Dict[int, SurfaceMeta] = {}
    for location, sets in final_data.items():
        for set_key, entry in sets.items():
            set_num = parse_set_number(set_key)
            for fl in entry.get("inner", []):
                lookup[int(fl)] = SurfaceMeta(location, set_num, "Inner")
            for fl in entry.get("outer", []):
                lookup[int(fl)] = SurfaceMeta(location, set_num, "Outer")
    return lookup


def main():
    csv_main = r"C:\Users\vmylavarapu\Downloads\Surface Sets (1).csv"
    csv_outer = (
        Path(__file__).resolve().parent / "OutsideSurfaces.csv"
    )

    final_data = load_final_data(csv_main, csv_outer)
    pprint(final_data, width=500, sort_dicts=True)


if __name__ == "__main__":
    main()
