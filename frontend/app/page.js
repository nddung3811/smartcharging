import Link from "next/link";

export default function LandingPage() {
  return (
    <main className="landing">
      <nav className="landing-nav">
        <span className="brand"><span className="brand-mark">V</span> VOLT<span>FLOW</span></span>
        <Link href="/login" className="button button-ghost">Đăng nhập <span>↗</span></Link>
      </nav>
      <section className="hero">
        <div className="hero-copy">
          <span className="eyebrow"><i /> HẠ TẦNG SẠC THÔNG MINH</span>
          <h1>Năng lượng đúng lúc.<br/><em>Hành trình đúng nhịp.</em></h1>
          <p>Điều phối sạc xe điện bằng AI, tối ưu theo giá điện và tải lưới—trong khi mọi quyết định quan trọng vẫn thuộc về bạn.</p>
          <div className="hero-actions">
            <Link href="/login" className="button button-primary">Bắt đầu điều phối <span>→</span></Link>
            <a href="#capabilities" className="button button-quiet">Khám phá hệ thống</a>
          </div>
          <div className="trust-row"><span>✓ Tối ưu chi phí</span><span>✓ Theo dõi thời gian thực</span><span>✓ Human-in-the-loop</span></div>
        </div>
        <div className="energy-orbit" aria-label="Minh họa năng lượng thông minh">
          <div className="orbit orbit-one"/><div className="orbit orbit-two"/>
          <div className="energy-core"><strong>72%</strong><span>ĐANG TỐI ƯU</span></div>
          <div className="float-card float-top"><small>GIÁ ĐIỆN THẤP NHẤT</small><strong>01:00 — 04:30</strong></div>
          <div className="float-card float-bottom"><span className="pulse"/><small>LƯỚI ỔN ĐỊNH</small><strong>68% công suất</strong></div>
        </div>
      </section>
      <section className="capabilities" id="capabilities">
        <article><span>01</span><h3>Lập lịch thông minh</h3><p>Tự động chọn khung giờ và công suất phù hợp với mục tiêu của bạn.</p></article>
        <article><span>02</span><h3>AI Assistant</h3><p>Điều khiển bằng ngôn ngữ tự nhiên, phản hồi trực tiếp theo thời gian thực.</p></article>
        <article><span>03</span><h3>Bạn giữ quyền quyết định</h3><p>Mọi thay đổi nhạy cảm đều dừng lại để chờ phê duyệt rõ ràng.</p></article>
      </section>
    </main>
  );
}
