"use client";

import { useId, useState } from "react";
import { NavIcon } from "@/components/Icons";

export function PasswordField({ label, className = "", ...inputProps }) {
  const [visible, setVisible] = useState(false);
  const inputId = useId();

  return (
    <div className={className}>
      <label htmlFor={inputId}>{label}</label>
      <span className="password-input-wrap">
        <input {...inputProps} id={inputId} type={visible ? "text" : "password"} />
        <button
          type="button"
          className="password-visibility"
          aria-label={visible ? "Ẩn ký tự đã nhập" : "Hiện ký tự đã nhập"}
          title={visible ? "Ẩn ký tự đã nhập" : "Hiện ký tự đã nhập"}
          onClick={() => setVisible((current) => !current)}
        >
          <NavIcon name={visible ? "eyeOff" : "eye"} />
        </button>
      </span>
    </div>
  );
}
