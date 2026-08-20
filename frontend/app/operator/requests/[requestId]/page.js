"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Shell, Section, Status } from "../../../../components/Shell";
import { productApi } from "../../../../lib/api";

function formatMinute(minute) {
  if (minute === null || minute === undefined) return "Not available";
  return Math.floor(minute / 60) + ":" + String(minute % 60).padStart(2, "0");
}

function stationName(stationId) {
  return stationId ? stationId.replace("station-", "Station ") : "Not available";
}

export default function RequestPage() {
  const { requestId } = useParams();
  const [data, setData] = useState(null);

  useEffect(() => {
    productApi("/api/product/snapshot").then(setData);
  }, []);

  const request = data?.requests?.find((item) => item.request_id === requestId);
  const operational = request?.current_operational_state;
  const alternatives = request?.current_verified_alternatives || [];
  const authority = request?.authority_summary || {};
  const events = (data?.events || []).filter(
    (event) => event.request_id === requestId || event.request_id === undefined,
  );

  return (
    <Shell role="operator">
      <div className="page-heading">
        <div>
          <span className="eyebrow">REQUEST DETAIL</span>
          <h1>{requestId}</h1>
          <p>Cross-authority lifecycle view for runtime, verifier, workflow and agent evidence.</p>
        </div>
        {request && <Status value={request.status} />}
      </div>

      {request && (
        <>
          <Section eyebrow="CURRENT SUMMARY" title="What needs attention now">
            <div className="grid">
              <div className="span-4 panel summary-item">
                <span className="eyebrow">CURRENT WORKFLOW</span>
                <strong>{request.current_workflow?.label || "Not available"}</strong>
                <small>{request.current_workflow?.stage || "Not available"}</small>
              </div>
              <div className="span-4 panel summary-item">
                <span className="eyebrow">CURRENT OPERATIONAL STATE</span>
                <strong>{operational ? stationName(operational.station_id) : "Not available"}</strong>
                <small>
                  {operational
                    ? (operational.charger_id || "Charger not available") + " · " +
                      (operational.phase || operational.service_status || "No runtime state")
                    : "No current runtime context"}
                </small>
              </div>
              <div className="span-4 panel summary-item">
                <span className="eyebrow">DRIVER ACTION</span>
                <strong>{request.driver_action?.label || "Not available"}</strong>
                <small>{request.driver_action?.detail || "Not available"}</small>
              </div>
            </div>
          </Section>

          <Section eyebrow="WORKFLOW" title="Current workflow steps">
            <div className="panel workflow-steps">
              {(request.workflow_steps || []).map((step) => (
                <div className={"workflow-step workflow-" + step.status} key={step.stage}>
                  <span>{step.status}</span>
                  <strong>{step.stage.replaceAll("_", " ")}</strong>
                </div>
              ))}
            </div>
          </Section>

          <Section eyebrow="VERIFIED ALTERNATIVES" title="Current verified offer set">
            <div className="offer-list">
              {alternatives.length ? alternatives.map((offer) => (
                <div className="offer" key={offer.offer_id}>
                  <div>
                    <Status value={offer.status} />
                    <h3>{stationName(offer.station_id)}</h3>
                    <div className="offer-meta">
                      <span>{offer.charger_id || "Charger not available"} · {offer.connector || "Connector not available"}</span>
                      <span>Travel {offer.travel_minutes} min</span>
                      <span>Estimated arrival {formatMinute(offer.arrival_minute)}</span>
                      <span>Charging start {formatMinute(offer.charging_start_minute)}</span>
                      <span>Estimated completion {formatMinute(offer.completion_minute)}</span>
                    </div>
                    <div className="offer-note">
                      Verifier {offer.verification_status || "Not available"} · {offer.preference || "Relationship not available"} · source {offer.source_version || "Not available"}. Non-binding alternative.
                    </div>
                  </div>
                </div>
              )) : <div className="panel muted">No current verified alternative is available.</div>}
            </div>
          </Section>

          <Section eyebrow="AUTHORITY SUMMARY" title="Evidence source layers">
            <div className="panel authority-list">
              {["RUNTIME", "VERIFIER", "WORKFLOW", "AGENT"].map((source) => {
                const item = authority[source] || {};
                return (
                  <div className="data-row" key={source}>
                    <div>
                      <strong>{source}</strong>
                      <small>{item.label || "Not available"}</small>
                    </div>
                    <Status value={item.available ? "AVAILABLE" : "NOT_AVAILABLE"} />
                  </div>
                );
              })}
            </div>
          </Section>

          <Section eyebrow="AUTHORITY TIMELINE" title="What each layer said">
            <div className="panel timeline">
              {events.length ? events.slice(0, 12).reverse().map((event) => (
                <div className="timeline-row" key={event.id}>
                  <time>{event.minute} min</time>
                  <span className="source">{event.source}</span>
                  <span>{event.message}</span>
                </div>
              )) : <div className="muted">No request events are currently available.</div>}
            </div>
          </Section>

          {request.proposal && (
            <Section eyebrow="NON-BINDING ARTIFACT" title="ActionProposal">
              <div className="proposal">
                <strong>ACTION PROPOSAL READY</strong>
                <p>
                  {stationName(request.proposal.station_id)} · {request.proposal.proposal_id}
                  <br />
                  Source {request.proposal.source_version}. Not a reservation, admission or commit.
                </p>
              </div>
            </Section>
          )}
        </>
      )}
    </Shell>
  );
}
