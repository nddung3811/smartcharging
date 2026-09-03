"use client";

import { useId, useState } from "react";
import Image from "next/image";
import { NavIcon } from "@/components/Icons";

export function PasswordField({
  label,
  className = "",
  leadingIconSrc,
  visibilityIconSrc,
  ...inputProps
}) {
  const [visible, setVisible] = useState(false);
  const inputId = useId();

  return (
    <div className={className}>
      <label htmlFor={inputId}>{label}</label>
      <span className="password-input-wrap">
        {leadingIconSrc && (
          <Image
            className="login-field-icon"
            src={leadingIconSrc}
            width={24}
            height={24}
            alt=""
            aria-hidden="true"
          />
        )}
        <input {...inputProps} id={inputId} type={visible ? "text" : "password"} />
        <button
          type="button"
          className="password-visibility"
          aria-label={visible ? "Ẩn ký tự đã nhập" : "Hiện ký tự đã nhập"}
          title={visible ? "Ẩn ký tự đã nhập" : "Hiện ký tự đã nhập"}
          onClick={() => setVisible((current) => !current)}
        >
          {visibilityIconSrc && !visible && (
            <Image
              className="login-visibility-icon"
              src={visibilityIconSrc}
              width={24}
              height={24}
              alt=""
              aria-hidden="true"
            />
          )}
          <span className={`password-visibility-default${visibilityIconSrc && !visible ? " has-mobile-alternative" : ""}`}>
            <NavIcon name={visible ? "eyeOff" : "eye"} />
          </span>
        </button>
      </span>
    </div>
  );
}
