import Link from "next/link";
import { LogoMark } from "@/components/Icons";

export default function LandingPage() {
  return (
    <main className="landing">
      <nav className="landing-nav">
        <span className="brand"><LogoMark /><span>SmartCharging</span></span>
        <Link href="/login" className="button button-ghost">Đăng nhập <span>↗</span></Link>
      </nav>
      <section className="hero">
        <div className="hero-copy">
          <span className="eyebrow"><i /> MẠNG LƯỚI SẠC ĐÔ THỊ</span>
          <h1>Tìm trạm và sạc xe<br/><em>dễ dàng hơn.</em></h1>
          <p>Xem trạm gần bạn, kiểm tra cổng trống, lập lịch phù hợp và theo dõi toàn bộ quá trình sạc trong một ứng dụng.</p>
          <div className="hero-actions">
            <Link href="/login" className="button button-primary">Bắt đầu sử dụng <span>→</span></Link>
            <a href="#capabilities" className="button button-quiet">Khám phá hệ thống</a>
          </div>
          <div className="trust-row"><span>✓ Tối ưu chi phí</span><span>✓ Theo dõi thời gian thực</span><span>✓ Human-in-the-loop</span></div>
        </div>
        <div className="energy-orbit" aria-label="Minh họa năng lượng thông minh">
          <div className="orbit orbit-one"/><div className="orbit orbit-two"/>
          <div className="energy-core"><strong>12</strong><span>TRẠM GẦN BẠN</span></div>
          <div className="float-card float-top"><small>CỔNG ĐANG TRỐNG</small><strong>8 cổng sẵn sàng</strong></div>
          <div className="float-card float-bottom"><span className="pulse"/><small>XE CỦA BẠN</small><strong>72% pin</strong></div>
        </div>
      </section>
      <section className="capabilities" id="capabilities">
        <article><span>01</span><h3>Lập lịch thông minh</h3><p>Tự động chọn khung giờ và công suất phù hợp với mục tiêu của bạn.</p></article>
        <article><span>02</span><h3>Trợ lý sạc</h3><p>Gửi nhu cầu bằng ngôn ngữ tự nhiên và nhận phương án dễ hiểu.</p></article>
        <article><span>03</span><h3>Bạn giữ quyền quyết định</h3><p>Mọi thay đổi nhạy cảm đều dừng lại để chờ phê duyệt rõ ràng.</p></article>
      </section>
    </main>
  );
}
