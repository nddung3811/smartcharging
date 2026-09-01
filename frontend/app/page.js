import Link from "next/link";
import Image from "next/image";
import { BrandLogo } from "@/components/BrandLogo";

export default function LandingPage() {
  return (
    <main className="landing">
      <nav className="landing-nav">
        <span className="brand">
          <BrandLogo className="landing-brand-logo" />
          <span>SmartCharging</span>
        </span>
        <Link href="/login" className="button button-ghost">Đăng nhập <span>↗</span></Link>
      </nav>
      <section className="hero">
        <div className="hero-copy">
          <span className="eyebrow"><i /> MẠNG LƯỚI SẠC ĐÔ THỊ</span>
          <h1>Tìm trạm và sạc xe<br/><em>dễ dàng hơn.</em></h1>
          <p>Xem trạm gần bạn, kiểm tra cổng trống, lập lịch phù hợp và theo dõi toàn bộ quá trình sạc trong một ứng dụng.</p>
          <div className="hero-actions">
            <Link href="/register" className="button button-primary">Bắt đầu sử dụng <span>→</span></Link>
            <a href="#capabilities" className="button button-quiet">Khám phá hệ thống</a>
          </div>
          <div className="trust-row" aria-label="Lợi ích chính">
            <span>
              <span className="benefit-icon-tile" aria-hidden="true"><span className="benefit-icon benefit-icon-optimize" /></span>
              <span className="benefit-copy"><strong className="benefit-mobile-label">Tối ưu phương án sạc</strong><small className="benefit-description">Đề xuất trạm sạc phù hợp nhất cho bạn.</small><span className="benefit-desktop-label">✓ Tối ưu chi phí</span></span>
            </span>
            <span>
              <span className="benefit-icon-tile" aria-hidden="true"><span className="benefit-icon benefit-icon-realtime" /></span>
              <span className="benefit-copy"><strong className="benefit-mobile-label">Theo dõi tức thời</strong><small className="benefit-description">Cập nhật trạng thái sạc theo thời gian thực.</small><span className="benefit-desktop-label">✓ Theo dõi thời gian thực</span></span>
            </span>
            <span>
              <span className="benefit-icon-tile" aria-hidden="true"><span className="benefit-icon benefit-icon-control" /></span>
              <span className="benefit-copy"><strong className="benefit-mobile-label">Chủ động quyết định</strong><small className="benefit-description">Kiểm soát hành trình và chi phí sạc của bạn.</small><span className="benefit-desktop-label">✓ Human-in-the-loop</span></span>
            </span>
          </div>
        </div>
        <div className="energy-orbit" role="img" aria-label="12 trạm gần bạn, 8 cổng đang sẵn sàng và xe còn 72 phần trăm pin">
          <Image className="radar-map" src="/mobile-landing/radar-map.svg" fill sizes="(max-width: 760px) calc(100vw - 40px), 0px" alt="" />
          <div className="orbit orbit-one"/><div className="orbit orbit-two"/>
          <div className="energy-core"><strong>12</strong><span>TRẠM GẦN BẠN</span></div>
          <div className="float-card float-top">
            <span className="float-card-icon"><Image src="/mobile-landing/icon-station.svg" width={32} height={32} alt="" /></span>
            <span className="float-card-copy"><small>CỔNG ĐANG TRỐNG</small><strong>8 cổng sẵn sàng</strong></span>
          </div>
          <div className="float-card float-bottom">
            <span className="pulse"/>
            <span className="float-card-icon"><Image src="/mobile-landing/icon-car.svg" width={32} height={32} alt="" /></span>
            <span className="float-card-copy"><small>XE CỦA BẠN</small><strong>72% pin</strong></span>
          </div>
        </div>
      </section>
      <section className="capabilities" id="capabilities">
        <h2 className="capabilities-title">Vì sao nên chọn SmartCharging?</h2>
        <article>
          <span className="feature-number">01</span>
          <span className="feature-icon"><Image src="/mobile-landing/icon-calendar.svg" width={32} height={32} alt="" /></span>
          <div className="feature-copy"><h3>Lập lịch thông minh</h3><p>Tự động chọn khung giờ và công suất phù hợp với mục tiêu của bạn.</p></div>
        </article>
        <article>
          <span className="feature-number">02</span>
          <span className="feature-icon"><Image src="/mobile-landing/icon-assistant.svg" width={32} height={32} alt="" /></span>
          <div className="feature-copy"><h3>Trợ lý sạc</h3><p>Gửi nhu cầu bằng ngôn ngữ tự nhiên và nhận phương án dễ hiểu.</p></div>
        </article>
        <article>
          <span className="feature-number">03</span>
          <span className="feature-icon"><Image src="/mobile-landing/icon-shield-user.svg" width={32} height={32} alt="" /></span>
          <div className="feature-copy"><h3>Bạn giữ quyền quyết định</h3><p>Mọi thay đổi quan trọng đều cần bạn xác nhận trước khi thực hiện.</p></div>
        </article>
      </section>
    </main>
  );
}
