# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""CLI entry point for ifc2imdf."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="ifc2imdf",
        description="Convert an IFC building model to an IMDF ZIP archive.",
    )
    parser.add_argument("input", type=Path, help="Path to the .ifc or .ifczip file")
    parser.add_argument(
        "-o", "--output", type=Path, default=None,
        help="Output path for the IMDF ZIP (default: <input>.imdf.zip)",
    )
    parser.add_argument(
        "--lat", type=float, default=None, help="Override building latitude (WGS84)"
    )
    parser.add_argument(
        "--lon", type=float, default=None, help="Override building longitude (WGS84)"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    if not args.input.exists():
        print(f"Error: file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    output_path: Path = args.output or args.input.with_suffix(".imdf.zip")

    from .builder import convert

    print(f"Converting {args.input} …")
    zip_bytes, building_name = convert(args.input, override_lat=args.lat, override_lon=args.lon)

    output_path.write_bytes(zip_bytes)
    print(f"Done. IMDF archive written to: {output_path}  ({len(zip_bytes) // 1024} KB)")
