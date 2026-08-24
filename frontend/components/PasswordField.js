"use client";

import { useState } from "react";
import { NavIcon } from "@/components/Icons";

export function PasswordField({ label, className = "", ...inputProps }) {
  const [visible, setVisible] = useState(false);

  return (
    <label className={className}>
      {label}
      <span className="password-input-wrap">
        <input {...inputProps} type={visible ? "text" : "password"} />
        <button
          type="button"
          className="password-visibility"
          aria-label={visible ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
          title={visible ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
          onClick={() => setVisible((current) => !current)}
        >
          <NavIcon name={visible ? "eyeOff" : "eye"} />
        </button>
      </span>
    </label>
  );
}
