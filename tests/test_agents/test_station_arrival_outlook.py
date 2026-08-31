"""Chọn trạm theo khả năng còn chỗ LÚC TỚI NƠI, không chỉ theo khoảng cách.

Trạm gần nhất chưa chắc là trạm tốt nhất: một trạm sát bên nhưng kín cổng vào
lúc tài xế tới nơi thì tệ hơn một trạm xa hơn vài phút mà cắm được ngay. Các
test dưới đây khoá lại đúng hành vi đó, kể cả khi dự báo không dùng được.
"""

from dataclasses import dataclass

from src.agents.nodes.station_assistance import (
    _choose_station,
    _outlook_sentence,
)


@dataclass
class _StubForecast:
    """Đủ trường cho phần chọn trạm và câu mô tả, không cần mô hình thật."""

    probability_free: float
    lead_minutes: int = 20
    predicted_busy: float = 3.0
    capacity: int = 6

    @property
    def label(self) -> str:
        if self.probability_free >= 0.7:
            return "Nhiều khả năng còn chỗ"
        if self.probability_free >= 0.4:
            return "Có thể phải chờ"
        return "Khả năng cao phải chờ"


def _stations(*codes: str) -> list[dict]:
    """Danh sách trạm đã sắp theo khoảng cách tăng dần, như tool trả về."""

    return [{"id": f"0000000{index}", "code": code} for index, code in enumerate(codes)]


def test_giu_tram_gan_nhat_khi_tram_do_van_con_cho():
    stations = _stations("GAN", "XA")
    outlook = {
        "00000000": _StubForecast(probability_free=0.9),
        "00000001": _StubForecast(probability_free=0.95),
    }

    assert _choose_station(stations, outlook)["code"] == "GAN"


def test_bo_qua_tram_gan_nhat_khi_du_bao_sap_kin():
    """Đây là giá trị cốt lõi: tránh đẩy tài xế tới nơi rồi phải chờ."""

    stations = _stations("GAN", "XA")
    outlook = {
        "00000000": _StubForecast(probability_free=0.15),  # gần nhưng sắp kín
        "00000001": _StubForecast(probability_free=0.88),  # xa hơn, còn chỗ
    }

    assert _choose_station(stations, outlook)["code"] == "XA"


def test_khong_tram_nao_chac_con_cho_thi_giu_tram_gan_nhat():
    """Không có lựa chọn tốt thì vẫn phải trả lời, kèm cảnh báo ở câu mô tả."""

    stations = _stations("GAN", "XA")
    outlook = {
        "00000000": _StubForecast(probability_free=0.20),
        "00000001": _StubForecast(probability_free=0.30),
    }

    assert _choose_station(stations, outlook)["code"] == "GAN"


def test_thieu_du_bao_thi_ve_dung_hanh_vi_cu():
    """Thiếu mô hình không được làm hỏng tính năng — chỉ mất phần tăng thêm."""

    stations = _stations("GAN", "XA")

    assert _choose_station(stations, {})["code"] == "GAN"


def test_chi_xet_so_tram_gioi_han_de_khong_cham():
    """Trạm thứ năm dù rảnh cũng không được xét: chấm cả danh sách quá chậm."""

    stations = _stations("A", "B", "C", "D", "E")
    outlook = {
        "00000000": _StubForecast(probability_free=0.1),
        "00000001": _StubForecast(probability_free=0.1),
        "00000002": _StubForecast(probability_free=0.1),
        "00000003": _StubForecast(probability_free=0.1),
        "00000004": _StubForecast(probability_free=0.99),
    }

    assert _choose_station(stations, outlook)["code"] == "A"


def test_cau_mo_ta_neu_ro_moc_thoi_gian_va_do_chac_chan():
    sentence = _outlook_sentence(
        _StubForecast(probability_free=0.87, lead_minutes=23, predicted_busy=5.1, capacity=8)
    )

    assert "23 phút" in sentence
    assert "87%" in sentence
    assert "5.1/8" in sentence


def test_khong_co_du_bao_thi_khong_them_cau_nao():
    assert _outlook_sentence(None) == ""
