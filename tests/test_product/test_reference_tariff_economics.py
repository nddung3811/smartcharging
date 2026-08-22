from dataclasses import dataclass
from decimal import Decimal

from src.data_pipeline.tariff_profiles import TariffProvider
from src.economics import CostComponentStatus, evaluate_operating_cost
from src.product.demo import ProductDemoService


@dataclass(frozen=True)
class Slice:
    request_id: str = "request"
    station_id: str = "station-x"
    charger_id: str = "charger"
    start_minute: int = 990
    end_minute: int = 1050
    allocated_power_kw: float = 60


def test_tou_schedule_crossing_boundary_is_costed_by_each_interval() -> None:
    provider = TariffProvider()
    profile = provider.profile_for_station("station-x")
    tariff = provider.schedule_for_profile(profile, 990, 1050)
    result = evaluate_operating_cost((Slice(),), tariff=tariff)
    assert result.status is CostComponentStatus.EVALUATED
    assert [(item.start_minute, item.end_minute, item.price_per_kwh) for item in result.energy.contributions] == [
        (990, 1020, Decimal("2500")),
        (1020, 1050, Decimal("3200")),
    ]
    assert result.total_cost == Decimal("171000")


def test_product_economics_uses_configured_procurement_tariff_evidence_only() -> None:
    service = ProductDemoService()
    service._recommender = service._deterministic_recommender
    body = service.recommend("RQ-TARIFF", "I need 20 kWh before 18:00, CCS2.")
    economic = body["offers"][0]["economic"]
    assert economic["availability"] == "EVALUATED"
    assert economic["currency"] == "VND"
    assert economic["tariff_profile_id"] == "vn-demo-tou-economy"
    assert economic["tariff_provenance"] == "P036_SIMULATED"
    assert economic["tariff_dataset_version"] == "p036-demo-v1"
    assert economic["proof_state"] == "EVIDENCE_ONLY"
    assert economic["reason"] is None
    assert not {"retail_price", "revenue", "profit"}.intersection(economic)
    assert body["verdict"] == "VERIFIED_FEASIBLE"
