import "./silent-velocity.css";
import { Hero } from "@/components/landing/Hero";

export const metadata = {
  title: "VinFast SmartCharge",
};

export default function LandingPage() {
  // Đúng một màn hình, không nav, không footer, không mục nào khác.
  // Nội dung năng lực nay nằm trong hero, hiện ra khi bấm Explore System.
  return (
    <main className="sv-page">
      <Hero />
    </main>
  );
}
