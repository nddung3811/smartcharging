"use client";

import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import { NavIcon } from "@/components/Icons";
import { formatNumber } from "@/lib/format";
import { vehicleImage } from "@/lib/vehicle-image";
import { formatLicensePlateInput, licensePlateHint } from "@/lib/license-plate";

export function VehicleCarousel({
  items = [],
  value = "",
  onChange,
  compact = false,
  licensePlate = "",
  onLicensePlateChange,
  showLicensePlate = false,
  licensePlateError = "",
  onLicensePlateBlur,
}) {
  const initial = Math.max(0, items.findIndex((item) => item.id === value));
  const [index, setIndex] = useState(initial);
  const [editingPlate, setEditingPlate] = useState(false);
  const touchStart = useRef(null);

  useEffect(() => {
    const next = items.findIndex((item) => item.id === value);
    if (next >= 0) {
      setIndex(next);
    }
  }, [items, value]);

  function select(itemIndex) {
    if (!items[itemIndex]) return;
    setIndex(itemIndex);
    setEditingPlate(false);
    onChange?.(items[itemIndex].id, items[itemIndex]);
  }

  function move(delta) {
    if (!items.length) return;
    select((index + delta + items.length) % items.length);
  }

  if (!items.length) {
    return <div className="vehicle-carousel-empty">Chưa có xe để chọn.</div>;
  }

  return (
    <div className={`vehicle-carousel${compact ? " compact" : ""}`}>
      <button type="button" className="vehicle-carousel-arrow previous" onClick={() => move(-1)} aria-label="Xe trước">‹</button>
      <div
        className="vehicle-carousel-stage"
        onTouchStart={(event) => { touchStart.current = event.touches[0]?.clientX; }}
        onTouchEnd={(event) => {
          const start = touchStart.current;
          const end = event.changedTouches[0]?.clientX;
          touchStart.current = null;
          if (start == null || end == null || Math.abs(end - start) < 35) return;
          move(end < start ? 1 : -1);
        }}
      >
        {items.map((item, itemIndex) => {
          const offset = circularOffset(itemIndex, index, items.length);
          const active = offset === 0;
          const visible = Math.abs(offset) <= 1;
          const model = item.vehicle_model || item;
          const specs = vehicleSpecs(item, model);
          const formation = vehicleFormation(offset);
          return (
            <article
              key={item.id}
              className={`vehicle-carousel-slide${active ? " is-active" : ""}${visible ? "" : " is-hidden"}`}
              style={{
                "--vehicle-x": formation.x,
                "--vehicle-y": formation.y,
                "--vehicle-scale": formation.scale,
                "--vehicle-mobile-x": formation.mobileX,
                "--vehicle-mobile-y": formation.mobileY,
                "--vehicle-mobile-scale": formation.mobileScale,
                "--vehicle-z": formation.z,
              }}
              aria-hidden={!visible}
              onClick={() => { if (!active) select(itemIndex); }}
              onKeyDown={(event) => {
                if (!active && ["Enter", " "].includes(event.key)) {
                  event.preventDefault();
                  select(itemIndex);
                }
              }}
              role={active ? undefined : "button"}
              tabIndex={!active && visible ? 0 : -1}
            >
              <div className="vehicle-showcase">
                <Image
                  className="vehicle-showcase-image"
                  src={vehicleImage(item)}
                  alt={model.display_name || "Xe điện"}
                  width={1200}
                  height={675}
                  sizes="(max-width: 720px) 100vw, 720px"
                  priority={compact && active}
                />
                <span className="vehicle-showcase-title">
                  <strong>{model.display_name || "Xe điện"}</strong>
                  {!showLicensePlate && <small>{item.license_plate || "Chưa có biển số"}</small>}
                </span>
                {active && showLicensePlate && (
                  editingPlate ? (
                    <label className="vehicle-plate-field" onClick={(event) => event.stopPropagation()}>
                      <NavIcon name="plate" />
                      <input
                        value={licensePlate}
                        onChange={(event) => onLicensePlateChange?.(formatLicensePlateInput(event.target.value))}
                        onBlur={() => {
                          if (onLicensePlateBlur?.() !== false) setEditingPlate(false);
                        }}
                        onKeyDown={(event) => {
                          if (["Enter", "Escape"].includes(event.key)) {
                            event.preventDefault();
                            event.currentTarget.blur();
                          }
                        }}
                        placeholder="Nhập biển số xe"
                        maxLength="10"
                        required
                        autoComplete="off"
                        autoFocus
                      />
                      {(licensePlateError || licensePlateHint(licensePlate)) && (
                        <small className={licensePlateError ? "vehicle-plate-tip error" : "vehicle-plate-tip"}>
                          {licensePlateError || licensePlateHint(licensePlate)}
                        </small>
                      )}
                    </label>
                  ) : (
                    <button
                      type="button"
                      className="vehicle-plate-trigger"
                      onClick={(event) => {
                        event.stopPropagation();
                        setEditingPlate(true);
                      }}
                    >
                      <NavIcon name="edit" />
                      <span>{licensePlate || "Nhập biển số xe"}</span>
                    </button>
                  )
                )}
                {active && (
                  <span className="vehicle-showcase-specs">
                    <small>Pin <strong>{formatNumber(specs.battery, " kWh")}</strong></small>
                    <small>DC <strong>{formatNumber(specs.dc, " kW")}</strong></small>
                    {specs.ac != null && <small>AC <strong>{formatNumber(specs.ac, " kW")}</strong></small>}
                    {specs.soc != null && <small>SoC <strong>{formatNumber(specs.soc, "%")}</strong></small>}
                  </span>
                )}
              </div>
            </article>
          );
        })}
      </div>
      <button type="button" className="vehicle-carousel-arrow next" onClick={() => move(1)} aria-label="Xe tiếp theo">›</button>
      <div className="vehicle-carousel-dots">
        {items.map((item, itemIndex) => <button type="button" key={item.id} className={itemIndex === index ? "active" : ""} aria-label={`Chọn xe ${itemIndex + 1}`} onClick={() => select(itemIndex)} />)}
      </div>
    </div>
  );
}

function circularOffset(itemIndex, activeIndex, length) {
  let offset = itemIndex - activeIndex;
  if (offset > length / 2) offset -= length;
  if (offset < -length / 2) offset += length;
  return offset;
}

function vehicleFormation(offset) {
  if (offset === 0) {
    return {
      x: "50%", y: "62%", scale: 1,
      mobileX: "50%", mobileY: "55%", mobileScale: 1, z: 5,
    };
  }
  const direction = Math.sign(offset);
  if (Math.abs(offset) === 1) {
    return {
      x: `${50 + direction * 28}%`, y: "34%", scale: 0.64,
      mobileX: `${50 + direction * 32}%`, mobileY: "35%",
      mobileScale: 0.56, z: 3,
    };
  }
  return {
    x: `${50 + direction * 43}%`, y: "55%", scale: 0.44,
    mobileX: `${50 + direction * 47}%`, mobileY: "54%",
    mobileScale: 0.38, z: 1,
  };
}

function vehicleSpecs(item, model) {
  return {
    battery: item.battery_capacity_kwh ?? model.battery_capacity_kwh,
    dc: model.max_dc_power_kw ?? item.max_charging_power_kw,
    ac: model.max_ac_power_kw,
    soc: item.current_soc,
  };
}
