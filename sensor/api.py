"""The entry points brain/ calls. T0007 owns the implementation; the signatures are the contract.

    sensor = Sensor(scope, emit, session_id)  # emit(Observation) called for every in-scope event
    await sensor.start()                      # attaches Chrome on CDP 127.0.0.1:9222, polls Excel
    await sensor.stop()

    source = ExcelSource(workbook, sheet)     # SourceAdapter, matches fields by header name
    snap = source.snapshot()                  # sensor.schema.SourceSnapshot

Ports used by the demo: Chrome CDP 9222, mock networking site 8790 (demo/), pet WebSocket 8787.
"""

from collections.abc import Callable

from sensor.schema import Observation, Scope, SourceSnapshot


class Sensor:  # implemented in sensor/observer.py
    def __init__(self, scope: Scope, emit: Callable[[Observation], None], session_id: str) -> None:
        from sensor.observer import SensorImpl

        self._impl = SensorImpl(scope, emit, session_id)

    async def start(self) -> None:
        await self._impl.start()

    async def stop(self) -> None:
        await self._impl.stop()

    def set_agent_active(self, active: bool) -> None:
        self._impl.set_agent_active(active)


class ExcelSource:  # implemented in sensor/excel.py
    def __init__(self, workbook: str, sheet: str | None = None) -> None:
        from sensor.excel import ExcelSourceImpl

        self._impl = ExcelSourceImpl(workbook, sheet)

    def snapshot(self) -> SourceSnapshot:
        return self._impl.snapshot()
