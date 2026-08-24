/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/**/*.{js,jsx}",
    "./components/**/*.{js,jsx}",
    "./features/**/*.{js,jsx}",
  ],
  theme: {
    extend: {},
  },
  corePlugins: {
    // Preflight reset toàn cục sẽ xoá sạch style của globals.css và
    // smartcharging.css, làm vỡ 18 trang hiện có. Tailwind ở dự án này chỉ
    // đóng vai trò thư viện utility cho landing page mới, không phải nền tảng
    // style của cả app, nên preflight phải tắt.
    preflight: false,
  },
  plugins: [],
};
