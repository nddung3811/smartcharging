import "./silent-velocity.css";
import { Hero } from "@/components/landing/Hero";

export const metadata = {
  title: "Tesla Model Three",
};

export default function LandingPage() {
  return (
    <main className="landing">
      <Hero />

      {/* Giữ nguyên mục năng lực: nút "Explore System" trỏ tới #capabilities,
          bỏ mục này đi là hỏng luồng điều hướng sẵn có. */}
      <section className="capabilities" id="capabilities">
        <article><span>01</span><h3>Lập lịch thông minh</h3><p>Tự động chọn khung giờ và công suất phù hợp với mục tiêu của bạn.</p></article>
        <article><span>02</span><h3>Trợ lý sạc</h3><p>Gửi nhu cầu bằng ngôn ngữ tự nhiên và nhận phương án dễ hiểu.</p></article>
        <article><span>03</span><h3>Bạn giữ quyền quyết định</h3><p>Mọi thay đổi nhạy cảm đều dừng lại để chờ phê duyệt rõ ràng.</p></article>
      </section>
    </main>
  );
}
