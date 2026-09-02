import Image from "next/image";

export function BrandLogo({ className = "", size = 40 }) {
  return (
    <Image
      className={className}
      src="/favicon_logo.svg"
      width={size}
      height={size}
      alt=""
      aria-hidden="true"
      priority
    />
  );
}
