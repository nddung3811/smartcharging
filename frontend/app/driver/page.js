"use client";

import { useEffect, useState } from "react";
import { Shell, Section, Status } from "../../components/Shell";
import { productApi } from "../../lib/api";

function formatMinute(minute) {
  if (minute === null || minute === undefined) return "Not available";
  return Math.floor(minute / 60) + ":" + String(minute % 60).padStart(2, "0");
}

export default function DriverPage() {
  const [energy, setEnergy] = useState("20");
  const [deadline, setDeadline] = useState("18:00");
  const [connector, setConnector] = useState("CCS2");
  const [preference, setPreference] = useState("PREFER");
  const [station, setStation] = useState("station-c");
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const refresh = () => productApi("/api/product/snapshot").then(setData).catch((err) => setError(err.message));
  useEffect(() => { refresh(); }, []);

  async function findOptions(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const preferenceText = preference === "ONLY" ? "only" : preference === "PREFER" ? "prefer" : "any";
    const phrase = "I need " + energy + " kWh before " + deadline + ", " + connector + ", " +
      preferenceText + " " + station.replace("station-", "Station ");
    try {
      const result = await productApi("/api/product/driver/chat", {
        method: "POST",
        body: JSON.stringify({ request_id: "RQ-1042", utterance: phrase }),
      });
      setData({ ...data, ...result });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function accept(stationId) {
    setBusy(true);
    try {
      const result = await productApi("/api/product/driver/requests/RQ-1042/accept", {
        method: "POST",
        body: JSON.stringify({ utterance: "Accept " + stationId }),
      });
      setData({ ...data, ...result });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function askWhy(stationId) {
    setBusy(true);
    try {
      const result = await productApi("/api/product/driver/chat", {
        method: "POST",
        body: JSON.stringify({ request_id: "RQ-1042", utterance: "Why " + stationId + "?" }),
      });
      setData({ ...data, ...result });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const request = data?.request;
  const offers = data?.offers || [];
  const proposal = request?.proposal;
  const workflowSteps = request?.workflow_steps || [];

  return (
    <Shell role="driver" onRefresh={refresh}>
      <div className="page-heading">
        <div>
          <span className="eyebrow">DRIVER WORKSPACE</span>
          <h1>Find a verified charging option</h1>
          <p>A guided decision flow with an explicit latest-state check.</p>
        </div>
        {request && <Status value={request.status} />}
      </div>

      {data?.mode === "fault" && (
        <div className="banner">
          <strong>CHARGING DISRUPTED</strong>
          <br />
          Station C C-02 faulted. A new verified alternative requires fresh acceptance; no vehicle movement was performed.
        </div>
      )}

      <div className="grid">
        <div className="span-8">
          <Section eyebrow="REQUEST" title="Charging needs">
            <form className="panel" onSubmit={findOptions}>
              <div className="form-grid">
                <div className="field">
                  <label htmlFor="energy">Required energy (kWh)</label>
                  <input id="energy" type="number" min="1" value={energy} onChange={(event) => setEnergy(event.target.value)} />
                </div>
                <div className="field">
                  <label htmlFor="connector">Connector</label>
                  <select id="connector" value={connector} onChange={(event) => setConnector(event.target.value)}>
                    <option>CCS2</option>
                    <option>CHADEMO</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="deadline">Charging deadline</label>
                  <input id="deadline" type="time" value={deadline} onChange={(event) => setDeadline(event.target.value)} />
                </div>
                <div className="field">
                  <label>Station preference</label>
                  <div className="segmented">
                    {[["ANY", "Any"], ["PREFER", "Prefer"], ["ONLY", "Only"]].map(([value, label]) => (
                      <label key={value}>
                        <input type="radio" name="preference" checked={preference === value} onChange={() => setPreference(value)} />
                        {label}
                      </label>
                    ))}
                  </div>
                </div>
                {preference !== "ANY" && (
                  <div className="field full">
                    <label htmlFor="station">Station</label>
                    <select id="station" value={station} onChange={(event) => setStation(event.target.value)}>
                      <option value="station-a">Station A</option>
                      <option value="station-b">Station B</option>
                      <option value="station-c">Station C</option>
                    </select>
                  </div>
                )}
              </div>
              <div className="form-actions">
                <button className="primary" disabled={busy}>{busy ? "Evaluating…" : "Find options"}</button>
              </div>
            </form>
          </Section>

          {error && <p className="error">{error}</p>}

          {offers.length > 0 && (
            <Section
              eyebrow={data?.mode === "fault" ? "VERIFIED ALTERNATIVES" : "VERIFIED OPTIONS"}
              title="Review a charging option"
            >
              <div className="offer-list">
                {offers.map((offer) => (
                  <div className="offer" key={offer.offer_id}>
                    <div>
                      <Status value={offer.status} />
                      <h3>{offer.station_id.replace("station-", "Station ")}</h3>
                      <div className="offer-meta">
                        <span>{offer.charger_id || "Charger not available"} · {offer.connector || connector}</span>
                        <span>Travel {offer.travel_minutes} min</span>
                        <span>Estimated arrival {formatMinute(offer.arrival_minute)}</span>
                        <span>Charging start {formatMinute(offer.charging_start_minute)}</span>
                        <span>Estimated completion {formatMinute(offer.completion_minute)}</span>
                      </div>
                      <div className="offer-note">
                        Verifier {offer.verification_status || "Not available"} · {offer.preference || "Relationship not available"} · source {offer.source_version}.{" "}
                        {data?.mode === "fault"
                          ? "This new alternative requires fresh acceptance and does not move the vehicle."
                          : "This is not a reservation."}
                      </div>
                    </div>
                    <div>
                      <button className="secondary-button" onClick={() => askWhy(offer.station_id)}>Why this station?</button>
                      <button className="primary" style={{ marginTop: 8 }} onClick={() => accept(offer.station_id)} disabled={busy}>
                        Accept this {data?.mode === "fault" ? "alternative" : "option"}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </Section>
          )}

          {request?.driver_action && (
            <Section eyebrow="NEXT ACTION" title={request.driver_action.label}>
              <div className="panel"><p className="muted">{request.driver_action.detail}</p></div>
            </Section>
          )}

          {proposal && (
            <Section eyebrow="WORKFLOW" title="ActionProposal">
              <div className="proposal">
                <strong>ACTION PROPOSAL READY</strong>
                <p>
                  {proposal.station_id} · proposal {proposal.proposal_id}
                  <br />
                  Verified at minute {proposal.validated_at_minute}. This artifact is non-binding: not a reservation, admission or committed charging session.
                </p>
              </div>
            </Section>
          )}

          {data?.reply && (
            <Section eyebrow="GROUNDED EXPLANATION" title="Evidence">
              <div className="panel">
                <p className="muted">{data.reply}</p>
                {data.verdict && <Status value={data.verdict} />}
              </div>
            </Section>
          )}
        </div>

        <aside className="span-4">
          <Section eyebrow="CURRENT REQUEST" title="Workflow">
            <div className="panel rail workflow-steps">
              {workflowSteps.length ? workflowSteps.map((step) => (
                <div className={"rail-item workflow-" + step.status} key={step.stage}>
                  <strong>{step.stage.replaceAll("_", " ")}</strong>
                  <span>{step.status}</span>
                </div>
              )) : <div className="muted">Submit a request to begin the workflow.</div>}
            </div>
          </Section>
        </aside>
      </div>
    </Shell>
  );
}
