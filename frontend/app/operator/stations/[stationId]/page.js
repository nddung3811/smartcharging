"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Shell, Section, Status } from "../../../../components/Shell";
import { productApi } from "../../../../lib/api";

function display(value) {
  return value === null || value === undefined ? "Not available" : value;
}

export default function StationPage() {
  const { stationId } = useParams();
  const [station, setStation] = useState(null);

  useEffect(() => {
    productApi("/api/product/snapshot").then((data) => {
      setStation(data.stations.find((item) => item.id === stationId));
    });
  }, [stationId]);

  const power = station?.site_power;
  const percent = power?.capacity_kw
    ? Math.min(100, (power.current_load_kw / power.capacity_kw) * 100)
    : 0;

  return (
    <Shell role="operator">
      <div className="page-heading">
        <div>
          <span className="eyebrow">STATION DETAIL</span>
          <h1>{station?.name || stationId}</h1>
          <p>Physical truth first. Station health and charger state remain separate.</p>
        </div>
        {station && <Status value={station.health} />}
      </div>

      <div className="grid">
        <div className="span-8">
          <Section eyebrow="SITE STATUS" title="Physical station state">
            <div className="panel summary-grid">
              <div className="summary-item">
                <span className="eyebrow">Station status</span>
                <Status value={station?.health} />
              </div>
              <div className="summary-item">
                <span className="eyebrow">Current minute</span>
                <strong>{display(station?.current_minute)}</strong>
              </div>
            </div>
          </Section>

          <Section eyebrow="POWER" title="Site power">
            <div className="panel power-panel">
              <div className="power-values">
                <strong>{display(power?.current_load_kw)} kW</strong>
                <span>of {display(power?.capacity_kw)} kW capacity</span>
              </div>
              {power && (
                <div className="meter-track" aria-label="Current site load">
                  <span className="meter-fill" style={{ width: percent + "%" }} />
                </div>
              )}
              <p className="muted">Source: {display(power?.source)}</p>
            </div>
          </Section>

          <Section eyebrow="CHARGERS" title="Authoritative charger inventory">
            <div className="panel data-list">
              {station?.chargers?.length ? station.chargers.map((charger) => (
                <div className="data-row" key={charger.id}>
                  <div>
                    <strong>{charger.id}</strong>
                    <small>{charger.connector} · {display(charger.power_kw)} kW nameplate</small>
                    {charger.session && (
                      <small>
                        Request {charger.session.request_id} · {charger.session.phase} · {charger.session.service_status}
                      </small>
                    )}
                  </div>
                  <Status value={charger.status} />
                </div>
              )) : <div className="muted">No charger data available.</div>}
            </div>
          </Section>
        </div>

        <aside className="span-4">
          <Section eyebrow="AFFECTED WORK" title="Current station work">
            <div className="panel data-list">
              {station?.affected_work?.length ? station.affected_work.map((work) => (
                <div className="data-row" key={work.request_id + "-" + work.charger_id}>
                  <div>
                    <strong>{work.request_id}</strong>
                    <small>{work.charger_id || "Charger not assigned"} · {work.phase}</small>
                  </div>
                  <Status value={work.service_status} />
                </div>
              )) : <div className="muted">No affected work is currently recorded.</div>}
            </div>
          </Section>

          <Section eyebrow="RECENT STATION EVENTS" title="Trusted station events">
            <div className="panel timeline">
              {station?.events?.length ? station.events.map((event) => (
                <div className="timeline-row" key={event.id}>
                  <time>{event.minute} min</time>
                  <span className="source">{event.source}</span>
                  <span>{event.message}</span>
                </div>
              )) : <div className="muted">No station events are currently available.</div>}
            </div>
          </Section>

          {station?.affected_work?.[0]?.request_id && (
            <Link
              className="secondary-button"
              href={"/operator/requests/" + station.affected_work[0].request_id}
            >
              Open affected request
            </Link>
          )}
        </aside>
      </div>
    </Shell>
  );
}
