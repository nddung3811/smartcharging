"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api/domain";
import { MapPicker } from "@/components/MapPicker";
import { LoadingBlock } from "@/components/AsyncState";
import { StatusBadge } from "@/components/StatusBadge";
import { useStationDiscovery } from "@/features/stations/useStationDiscovery";
import { formatNumber } from "@/lib/format";

const empty = {
  code: "",
  name: "",
  address: "",
  latitude: null,
  longitude: null,
  grid_power_limit_kw: 1000000,
  reserved_power_kw: 0,
  status: "active",
};

const stationForm = (station) => ({
  name: station.name,
  address: station.address || "",
  latitude: Number(station.latitude),
  longitude: Number(station.longitude),
  status: station.status,
});

export default function StationsPage() {
  const {
    stations,
    loading: discoveryLoading,
    error: discoveryError,
    hasMore: discoveryHasMore,
    requestViewport,
    loadDetail,
    mergeStations,
    removeStation,
  } = useStationDiscovery();
  const [types, setTypes] = useState(null);
  const [summary, setSummary] = useState(null);
  const [form, setForm] = useState(empty);
  const [mix, setMix] = useState({});
  const [show, setShow] = useState(false);
  const [selected, setSelected] = useState(null);
  const [editForm, setEditForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [nameQuery, setNameQuery] = useState("");

  useEffect(() => {
    let cancelled = false;
    // Hai lời gọi độc lập nhau nên tải riêng. Gộp bằng Promise.all thì bản đồ
    // thống kê chưa nạp sẽ kéo theo cả danh mục trụ, khiến trang không dựng
    // được dù danh mục trụ vẫn lấy về bình thường.
    api
      .chargerTypes()
      .then((typeData) => {
        if (!cancelled) setTypes(typeData);
      })
      .catch((loadError) => {
        // Không có danh mục trụ thì không thiết kế trạm được: đây mới là lỗi
        // chặn. Vẫn phải thoát khỏi trạng thái đang tải để người dùng thấy.
        if (cancelled) return;
        setError(loadError.message);
        setTypes([]);
      });

    api
      .stationDiscoverySummary()
      .then((summaryData) => {
        if (!cancelled) setSummary(summaryData);
      })
      .catch(() => {
        // Thống kê mạng lưới chỉ là thông tin phụ. Chưa nạp dữ liệu discovery
        // thì để trống phần đó, phần tạo và sửa trạm vẫn dùng được.
        if (!cancelled) setSummary(null);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const totals = useMemo(
    () =>
      (types || []).reduce(
        (sum, type) => {
          const quantity = Number(mix[type.id] || 0);
          return {
            chargers: sum.chargers + quantity,
            connectors: sum.connectors + quantity * type.connector_count,
            power: sum.power + quantity * Number(type.connector_max_power_kw) * type.connector_count,
          };
        },
        { chargers: 0, connectors: 0, power: 0 },
      ),
    [mix, types],
  );

  async function openStation(station) {
    setError("");
    try {
      const detail = await loadDetail(station);
      if (!detail) return;
      setSelected(detail);
      setEditForm(stationForm(detail));
      requestAnimationFrame(() =>
        document.getElementById("station-detail")?.scrollIntoView({ behavior: "smooth" }),
      );
    } catch (loadError) {
      setError(loadError.message);
    }
  }

  function locateNewStation() {
    if (!navigator.geolocation) {
      setError("Trình duyệt không hỗ trợ định vị.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setForm((current) => ({
          ...current,
          latitude: Number(coords.latitude.toFixed(6)),
          longitude: Number(coords.longitude.toFixed(6)),
        }));
        setError("");
      },
      (locationError) => setError(`Không thể lấy vị trí hiện tại: ${locationError.message}`),
      { enableHighAccuracy: true, maximumAge: 30_000, timeout: 12_000 },
    );
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const created = await api.createStation({
        ...form,
        idempotency_key: crypto.randomUUID(),
        charger_mix: types.map((type) => ({
          charger_type_id: type.id,
          quantity: Number(mix[type.id] || 0),
        })),
      });
      setForm(empty);
      setMix({});
      setShow(false);
      mergeStations([created]);
      setSummary((current) => current ? {
        ...current,
        operational_projection_count: current.operational_projection_count + 1,
      } : current);
    } catch (submitError) {
      setError(submitError.message);
    } finally {
      setBusy(false);
    }
  }

  async function saveStation(event) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const updated = await api.updateStation(selected.id, editForm);
      mergeStations([updated]);
      setSelected(updated);
      setEditForm(stationForm(updated));
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setSaving(false);
    }
  }

  async function deleteStation() {
    if (!window.confirm(`Xóa trạm ${selected.name}? Dữ liệu lịch sử vẫn được giữ lại.`)) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteStation(selected.id);
      removeStation(selected.id);
      setSelected(null);
      setEditForm(null);
    } catch (deleteError) {
      setError(deleteError.message);
    } finally {
      setBusy(false);
    }
  }

  // Lỗi phải được kiểm trước trạng thái đang tải. Nếu không, một lần tải hỏng
  // sẽ giữ trang ở "đang tải" vĩnh viễn và thông báo lỗi không bao giờ hiện ra.
  if (error && !types) {
    return (
      <>
        <div className="alert alert-error">{error}</div>
        <button className="button button-secondary" type="button" onClick={() => window.location.reload()}>
          Thử lại
        </button>
      </>
    );
  }
  if (!types) return <LoadingBlock />;

  const selectedIsOperational = Boolean(selected && !selected.discovery_id);
  const stationKeyword = nameQuery.trim().toLocaleLowerCase("vi");
  const visibleStations = stationKeyword
    ? stations.filter((station) => station.name.toLocaleLowerCase("vi").includes(stationKeyword))
    : stations;

  return (
    <>
      <header className="page-header">
        <div>
          <span className="overline">CHARGING NETWORK</span>
          <h1>Bản đồ và thiết kế trạm</h1>
          <p>Chọn một marker để xem trạm, hoặc tạo trạm mới bằng vị trí trên Mapbox.</p>
        </div>
        <button className="button button-primary" onClick={() => setShow((value) => !value)}>
          {show ? "Đóng thiết kế" : "+ Tạo trạm"}
        </button>
      </header>

      {(error || discoveryError) && <div className="alert alert-error">{error || discoveryError.message}</div>}
      <div className="station-network-summary" role="status">
        {summary ? `${summary.total} trạm trong mạng` : "Đang tải thống kê mạng…"}
        {discoveryLoading ? " · đang tải vùng bản đồ" : ""}
        {discoveryHasMore ? " · dữ liệu vùng đang rút gọn, phóng to để xem đủ trạm" : ""}
      </div>

      <label className="station-keyword-filter">
        <span>Tìm trạm theo tên</span>
        <input value={nameQuery} onChange={(event) => setNameQuery(event.target.value)} placeholder="Nhập tên trạm" />
      </label>

      <MapPicker
        latitude={show ? form.latitude : null}
        longitude={show ? form.longitude : null}
        stations={visibleStations}
        onViewportChange={requestViewport}
        isTruncated={discoveryHasMore}
        editable={show}
        onStationSelect={openStation}
        onChange={({ lat, lon }) =>
          setForm((current) => ({
            ...current,
            latitude: Number(lat.toFixed(6)),
            longitude: Number(lon.toFixed(6)),
          }))
        }
      />

      {show && (
        <form className="card form-card station-designer" onSubmit={submit}>
          <div className="card-header">
            <div>
              <h2>Thiết kế trạm mới</h2>
              <button type="button" className="button button-secondary station-locate-button" onClick={locateNewStation}>⌖ Dùng vị trí hiện tại</button>
            </div>
            <span>
              {totals.chargers} trụ · {totals.connectors} cổng ·{" "}
              {formatNumber(totals.power, " kW danh định")}
            </span>
          </div>
          <div className="form-grid">
            <Field label="Mã trạm">
              <input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required />
            </Field>
            <Field label="Tên trạm">
              <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
            </Field>
            <Field label="Địa chỉ">
              <input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
            </Field>
            <Field label="Tọa độ">
              <input readOnly value={form.latitude == null ? "Chưa chọn vị trí" : `${form.latitude}, ${form.longitude}`} />
            </Field>
          </div>
          <div className="charger-type-grid">
            {types.map((type) => (
              <article className="charger-type-card" key={type.id}>
                <span className="overline">
                  {type.charging_mode.toUpperCase()} · {type.connector_type.toUpperCase()}
                </span>
                <h3>{type.display_name}</h3>
                <p>{formatNumber(type.connector_max_power_kw, " kW/cổng")} · {type.connector_count} cổng/trụ</p>
                <div className="quantity">
                  <button type="button" onClick={() => setMix({ ...mix, [type.id]: Math.max(0, Number(mix[type.id] || 0) - 1) })}>−</button>
                  <strong>{mix[type.id] || 0}</strong>
                  <button type="button" onClick={() => setMix({ ...mix, [type.id]: Number(mix[type.id] || 0) + 1 })}>+</button>
                </div>
              </article>
            ))}
          </div>
          <div className="form-actions">
            <button type="button" className="button button-quiet" onClick={() => setShow(false)}>Hủy</button>
            <button className="button button-primary" disabled={busy || totals.chargers === 0 || form.latitude == null || form.longitude == null}>
              {busy ? "Đang cấp phát…" : "Tạo và kích hoạt trạm"}
            </button>
          </div>
        </form>
      )}

      <div className="vehicle-grid station-grid">
        {visibleStations.map((station) => (
          <article className="card vehicle-card" key={station.id}>
            <div className="card-header">
              <div>
                <h3>{station.name}</h3>
                <p>{station.address || `${station.latitude}, ${station.longitude}`}</p>
              </div>
              <StatusBadge status={station.status} />
            </div>
            <div className="spec-row">
              <span>TRỤ <strong>{station.chargers.length}</strong></span>
              <span>CỔNG <strong>{station.chargers.reduce((count, charger) => count + charger.connectors.length, 0)}</strong></span>
              <span>CÔNG SUẤT <strong>{formatNumber(station.chargers.reduce((sum, charger) => sum + Number(charger.max_power_kw), 0), " kW")}</strong></span>
            </div>
            <button type="button" className="button button-secondary button-full station-view-button" onClick={() => openStation(station)}>
              Xem / chỉnh sửa
            </button>
          </article>
        ))}
      </div>

      {selected && editForm && (
        <section id="station-detail" className="card form-card station-detail">
          <div className="card-header">
            <div>
              <span className="overline">{selected.code}</span>
              <h2>Chi tiết và chỉnh sửa trạm</h2>
            </div>
            <button type="button" className="button button-quiet" onClick={() => setSelected(null)}>Đóng</button>
          </div>

          <MapPicker
            latitude={editForm.latitude}
            longitude={editForm.longitude}
            stations={stations}
            editable={selectedIsOperational}
            onChange={({ lat, lon }) =>
              setEditForm((current) => ({
                ...current,
                latitude: Number(lat.toFixed(6)),
                longitude: Number(lon.toFixed(6)),
              }))
            }
          />

          {!selectedIsOperational && (
            <div className="alert">
              Trạm này mới có dữ liệu khám phá; cần được cấp phát vận hành trước khi chỉnh sửa.
            </div>
          )}

          <form onSubmit={saveStation}>
            <div className="form-grid">
              <Field label="Tên trạm">
                <input disabled={!selectedIsOperational} value={editForm.name} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} required />
              </Field>
              <Field label="Trạng thái">
                <select disabled={!selectedIsOperational} value={editForm.status} onChange={(e) => setEditForm({ ...editForm, status: e.target.value })}>
                  <option value="draft">Bản nháp</option>
                  <option value="active">Hoạt động</option>
                  <option value="busy">Bận</option>
                  <option value="inactive">Tạm ngưng</option>
                  <option value="maintenance">Bảo trì</option>
                </select>
              </Field>
              <Field label="Địa chỉ">
                <input disabled={!selectedIsOperational} value={editForm.address} onChange={(e) => setEditForm({ ...editForm, address: e.target.value })} />
              </Field>
              <Field label="Tọa độ">
                <input readOnly value={`${editForm.latitude}, ${editForm.longitude}`} />
              </Field>
            </div>
            <div className="form-actions">
              <button type="button" className="button button-danger" disabled={!selectedIsOperational || busy || saving} onClick={deleteStation}>{busy ? "Đang xóa…" : "Xóa trạm"}</button>
              <button type="button" className="button button-quiet" disabled={!selectedIsOperational} onClick={() => setEditForm(stationForm(selected))}>Hoàn tác</button>
              <button className="button button-primary" disabled={!selectedIsOperational || saving}>
                {saving ? "Đang lưu…" : "Lưu thay đổi"}
              </button>
            </div>
          </form>

          <div className="station-inventory">
            <div className="card-header">
              <h2>Cấu hình trụ và cổng sạc</h2>
              <span>{selected.chargers.length} trụ hiện có</span>
            </div>
            {selected.chargers.length === 0 ? (
              <div className="empty-state">Trạm chưa có trụ sạc.</div>
            ) : (
              <div className="data-list">
                {selected.chargers.map((charger) => (
                  <div className="data-row station-charger-row" key={charger.id}>
                    <div>
                      <strong>{charger.name || charger.code}</strong>
                      <small>{charger.code} · {charger.charger_type.display_name}</small>
                    </div>
                    <span>{formatNumber(charger.connectors[0]?.max_power_kw, " kW/cổng")}</span>
                    <span>{charger.connectors.length} cổng</span>
                    <div className="connector-badges">
                      {charger.connectors.map((connector) => (
                        <StatusBadge key={connector.id} status={connector.status} />
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      )}
    </>
  );
}

function Field({ label, children }) {
  return <label className="form-field">{label}{children}</label>;
}
