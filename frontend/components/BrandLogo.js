import Image from "next/image";

export function BrandLogo({ className = "", size = 40 }) {
  return (
    <Image
      className={className}
      src="/mobile-landing/logo-mark.svg"
      width={size}
      height={size}
      alt=""
      aria-hidden="true"
      priority
    />
  );
}
