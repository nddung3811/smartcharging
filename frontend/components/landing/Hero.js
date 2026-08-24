"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

/* Media theo đúng spec, không thay thế. */
const VIDEO_URL =
  "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260801_105009_11ee5801-b84c-47de-aeb9-c2d6b09cc9b1.mp4";
const BG_IMAGE_URL =
  "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260801_103814_7a9c8d16-a4d8-4c35-bc37-7ebdf371f007.png";
const CAR_IMAGE_URL =
  "https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260801_104712_62bfc705-99e6-431f-916e-079e958caac6.png";

const SLIDE_COUNT = 5;
const ACTIVE_SLIDE = 4;

/* Nội dung trước đây nằm ở mục #capabilities bên dưới trang. Nay hiển thị
   ngay trong khối mô tả của hero khi bấm Explore System, nên trang giữ đúng
   một màn hình duy nhất như thiết kế gốc. */
const CAPABILITIES = [
  {
    index: "01",
    title: "Lập lịch thông minh",
    body: "Tự động chọn khung giờ và công suất phù hợp với mục tiêu của bạn.",
  },
  {
    index: "02",
    title: "Trợ lý sạc",
    body: "Gửi nhu cầu bằng ngôn ngữ tự nhiên và nhận phương án dễ hiểu.",
  },
  {
    index: "03",
    title: "Bạn giữ quyền quyết định",
    body: "Mọi thay đổi nhạy cảm đều dừng lại để chờ phê duyệt rõ ràng.",
  },
];

export function Hero() {
  const [videoEnded, setVideoEnded] = useState(false);
  const [contentVisible, setContentVisible] = useState(false);
  const [showCapabilities, setShowCapabilities] = useState(false);
  const timerRef = useRef(null);
  const videoRef = useRef(null);

  function handleEnded() {
    setVideoEnded(true);
    timerRef.current = setTimeout(() => setContentVisible(true), 300);
  }

  useEffect(() => {
    // Trình duyệt có thể chặn autoplay, hoặc video lỗi mạng. Không có lối thoát
    // thì splash che vĩnh viễn và trang thành màn hình trắng — luôn phải có
    // đường lui để nội dung hiện ra.
    const node = videoRef.current;
    if (!node) return undefined;

    const fallback = setTimeout(() => {
      setVideoEnded((ended) => {
        if (!ended) setContentVisible(true);
        return true;
      });
    }, 8000);

    const playAttempt = node.play?.();
    if (playAttempt?.catch) playAttempt.catch(() => handleEnded());

    return () => {
      clearTimeout(fallback);
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const reveal = (base, hidden) =>
    `${base} transition-all duration-700 ${contentVisible ? "opacity-100 translate-x-0 translate-y-0 scale-100" : hidden}`;

  return (
    <section className="sv-root relative h-screen w-full overflow-hidden bg-[#F5F3F8]">
      {/* 1) LỚP ẢNH NỀN — z-0 */}
      <div className="absolute inset-0 z-0 flex items-center justify-center">
        <img
          src={BG_IMAGE_URL}
          alt=""
          aria-hidden="true"
          draggable={false}
          className="w-full h-auto sm:h-full sm:object-cover"
        />
      </div>
      <div className="pointer-events-none absolute inset-x-0 top-0 z-0 h-24 bg-gradient-to-b from-[#F5F3F8] to-transparent" />
      <div className="pointer-events-none absolute inset-x-0 bottom-0 z-0 h-24 bg-gradient-to-t from-[#F5F3F8] to-transparent" />

      {/* 3) DÒNG CHỮ KHỔNG LỒ — z-20, nằm SAU xe */}
      <div className="absolute inset-x-0 top-[19%] z-20 px-4 sm:px-8">
        <h1
          className={reveal(
            "hero-heading text-center select-none",
            "opacity-0 scale-95"
          )}
          style={{ transitionDelay: contentVisible ? "300ms" : "0ms" }}
        >
          MODEL THREE
        </h1>
      </div>

      {/* 4) ẢNH XE — z-30, che một phần dòng chữ */}
      <div className="pointer-events-none absolute inset-0 z-30 flex items-center justify-center">
        <img
          src={CAR_IMAGE_URL}
          alt="Tesla Model Three"
          draggable={false}
          className="w-full h-auto sm:h-full sm:object-cover"
        />
      </div>

      {/* 5) CỘT NỘI DUNG — z-40 */}
      <div className="relative z-40 flex h-full flex-col">
        {/* A) THANH THƯƠNG HIỆU */}
        <div className="pt-7 pb-4 text-center">
          <span
            className={reveal(
              "inline-block text-[10px] sm:text-[11px] font-bold tracking-[0.3em] sm:tracking-[0.4em] uppercase text-neutral-800",
              "opacity-0 -translate-y-4"
            )}
            style={{ transitionDelay: contentVisible ? "200ms" : "0ms" }}
          >
            T E S L A
          </span>
        </div>

        {/* B) SÂN KHẤU GIỮA + chấm chỉ báo slide bên phải */}
        <div className="relative flex-1">
          <div
            className={reveal(
              "absolute right-4 sm:right-8 md:right-12 top-1/2 -translate-y-1/2 flex flex-col items-center gap-3 sm:gap-5",
              "opacity-0 translate-x-4"
            )}
            style={{ transitionDelay: contentVisible ? "600ms" : "0ms" }}
          >
            {Array.from({ length: SLIDE_COUNT }, (_, index) => {
              const slide = index + 1;
              if (slide === ACTIVE_SLIDE) {
                return (
                  <button
                    key={slide}
                    type="button"
                    aria-label={`Slide ${slide}`}
                    className="relative grid h-6 w-6 sm:h-8 sm:w-8 place-items-center"
                  >
                    <svg
                      viewBox="0 0 32 32"
                      className="absolute inset-0 h-full w-full origin-center -rotate-90"
                      aria-hidden="true"
                    >
                      <circle
                        cx="16"
                        cy="16"
                        r="14"
                        fill="none"
                        stroke="#333"
                        strokeWidth="1.5"
                        strokeDasharray="88"
                        strokeDashoffset="22"
                      />
                    </svg>
                    <span className="relative text-[10px] font-bold text-neutral-800">
                      {slide}
                    </span>
                  </button>
                );
              }
              return (
                <button
                  key={slide}
                  type="button"
                  aria-label={`Slide ${slide}`}
                  className="h-2.5 w-2.5 sm:h-3 sm:w-3 rounded-full border border-neutral-400 transition-colors hover:border-neutral-600"
                />
              );
            })}
          </div>
        </div>

        {/* C) THANH THÔNG TIN DƯỚI */}
        <div
          className={reveal(
            "flex flex-col md:flex-row items-start md:items-end justify-between gap-4 sm:gap-6 px-5 sm:px-8 md:px-12 lg:px-16 pb-6 sm:pb-8 md:pb-10",
            "opacity-0 translate-y-6"
          )}
          style={{ transitionDelay: contentVisible ? "700ms" : "0ms" }}
        >
          {/* Khối FEATURE — ẩn cho tới khi bấm Explore System */}
          {showCapabilities && (
            <div className="sv-swap flex max-w-[420px] gap-3 pr-10 sm:pr-0">
              <div className="w-[3px] shrink-0 rounded-full bg-neutral-800" />
              <div>
                <h2 className="mb-2 text-xs sm:text-sm font-bold uppercase leading-tight tracking-wide text-neutral-900">
                  Feature
                </h2>
                <ul
                  id="capabilities"
                  className="sv-caps m-0 list-none p-0 text-[10px] sm:text-[11px] md:text-xs leading-[1.6] sm:leading-[1.7] text-neutral-600"
                >
                  {CAPABILITIES.map((item) => (
                    <li key={item.index} className="flex gap-2.5">
                      <span className="shrink-0 font-bold text-neutral-900">
                        {item.index}
                      </span>
                      <span>
                        <strong className="block font-semibold text-neutral-900">
                          {item.title}
                        </strong>
                        {item.body}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {/* Nút CTA bên phải — giữ nguyên luồng điều hướng hiện có */}
          <div className="flex flex-wrap gap-2 sm:gap-2.5 md:ml-auto">
            <button
              type="button"
              className="hero-btn hero-btn-outline"
              aria-expanded={showCapabilities}
              aria-controls="capabilities"
              onClick={() => setShowCapabilities((open) => !open)}
            >
              Explore System
            </button>
            <Link href="/login" className="hero-btn hero-btn-outline">
              Get Started
            </Link>
            <Link href="/login" className="hero-btn hero-btn-filled">
              Sign In
            </Link>
          </div>
        </div>
      </div>

      {/* 2) SPLASH VIDEO — z-50, che tất cả cho tới khi video kết thúc */}
      <div
        className={`absolute inset-0 z-50 flex items-center justify-center bg-[#F5F3F8] sm:bg-black transition-opacity duration-700 ${
          videoEnded ? "pointer-events-none opacity-0" : "opacity-100"
        }`}
      >
        <video
          ref={videoRef}
          src={VIDEO_URL}
          autoPlay
          muted
          playsInline
          onEnded={handleEnded}
          onError={handleEnded}
          className="w-full h-auto sm:h-full sm:object-cover"
        />
        <div className="pointer-events-none absolute inset-x-0 top-0 h-24 bg-gradient-to-b from-[#F5F3F8] to-transparent sm:hidden" />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-[#F5F3F8] to-transparent sm:hidden" />
      </div>
    </section>
  );
}

export default Hero;
