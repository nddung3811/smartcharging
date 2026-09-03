"use client";

import { useEffect, useState } from "react";
import { LoadingBlock } from "@/components/AsyncState";
import { api } from "@/lib/api/domain";
import { formatDateTime, formatNumber } from "@/lib/format";

export default function TelemetryPage() {
  const [chargers, setChargers] = useState(null);
  const [selected, setSelected] = useState("");
  const [grid, setGrid] = useState([]);
  const [records, setRecords] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    const end = new Date();
    const start = new Date(end.getTime() - 86_400_000);
    Promise.all([
      api.allChargers(),
      api.gridTelemetryHistory(start.toISOString(), end.toISOString()),
    ])
      .then(([chargerItems, gridItems]) => {
        setChargers(chargerItems);
        setGrid(gridItems);
        setSelected(chargerItems[0]?.id || "");
      })
      .catch((loadError) => setError(loadError.message));
  }, []);

  useEffect(() => {
    if (!selected) return;
    const end = new Date();
    const start = new Date(end.getTime() - 86_400_000);
    api.chargerTelemetryHistory(selected, start.toISOString(), end.toISOString())
      .then(setRecords)
      .catch((loadError) => setError(loadError.message));
  }, [selected]);

  if (!chargers) return <LoadingBlock />;
  return (
    <>
      <header className="page-header">
        <div>
          <span className="overline">OBSERVABILITY</span>
          <h1>Lịch sử telemetry 24 giờ</h1>
          <p>Đối chiếu tải lưới và số đo thực tế từ từng charger.</p>
        </div>
        <select value={selected} onChange={(event) => setSelected(event.target.value)}>
          {chargers.map((charger) => (
            <option value={charger.id} key={charger.id}>{charger.name || charger.code}</option>
          ))}
        </select>
      </header>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="panel-grid">
        <section className="card">
          <div className="card-header"><h2>Charger telemetry</h2><small>{records.length} mẫu</small></div>
          <div className="data-list">
            {records.slice(-30).reverse().map((record) => (
              <div className="data-row" key={record.id}>
                <span><strong>{formatNumber(record.power_kw, " kW")}</strong><small>{formatDateTime(record.occurred_at || record.measured_at)}</small></span>
                <span>{formatNumber(record.energy_kwh, " kWh")}</span>
                <span>{record.soc ?? "—"}%</span>
                <span>{record.status || "—"}</span>
              </div>
            ))}
          </div>
        </section>
        <section className="card">
          <div className="card-header"><h2>Grid telemetry</h2><small>{grid.length} mẫu</small></div>
          <div className="data-list">
            {grid.slice(-30).reverse().map((record) => (
              <div className="data-row" style={{ gridTemplateColumns: "1fr 1fr" }} key={record.id}>
                <span><strong>{formatNumber(record.total_load_kw, " kW")}</strong><small>{formatDateTime(record.measured_at)}</small></span>
                <span>EV {formatNumber(record.ev_load_kw, " kW")}</span>
              </div>
            ))}
          </div>
        </section>
      </div>
    </>
  );
}
