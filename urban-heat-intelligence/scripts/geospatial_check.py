"""Phase 4 geospatial dependency and real-data activation gate diagnostics."""

from __future__ import annotations

import platform
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from geospatial.gates import check_real_data_activation, get_geospatial_dependency_status  # noqa: E402
from geospatial.spatial_integration import check_sedona_availability  # noqa: E402


def main() -> int:
    """Print geospatial package availability and Bengaluru activation gate status."""
    deps = get_geospatial_dependency_status()
    sedona_info = check_sedona_availability()
    gate = check_real_data_activation(require_geospatial_libs=True)

    print("=" * 72)
    print("Urban Heat Intelligence - Phase 4 Geospatial Diagnostics")
    print("=" * 72)
    print(f"Python      : {platform.python_version()} ({sys.executable})")
    print("Dependencies:")
    for pkg, ok in deps.items():
        tag = "PASS" if ok else "WARNING"
        print(f"  [{tag:<7}] {pkg}: {'installed' if ok else 'not installed'}")
    print(f"Spatial Join: {sedona_info['note']}")
    print("-" * 72)
    print(f"Activation Gate ({gate.city_id}): status={gate.status.upper()} | ready={gate.ready}")
    for blocker in gate.blockers:
        print(f"  - Blocker: {blocker}")
    for rec in gate.recommendations:
        print(f"  - Action : {rec}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
