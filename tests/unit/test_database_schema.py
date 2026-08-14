from __future__ import annotations

from energy_api.db.models import TelemetryRow


def test_telemetry_source_column_accepts_citylearn_dataset_source_marker() -> None:
    source_column = TelemetryRow.__table__.c.source
    length = getattr(source_column.type, "length", None)

    assert length is not None
    assert length >= len("CITYLEARN:baeda_3dem:scn_S01")
