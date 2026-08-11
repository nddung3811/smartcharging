"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/components/providers/AuthProvider";

export default function RegisterPage(){
  const router=useRouter(),{signUp}=useAuth();
  const [form,setForm]=useState({full_name:"",email:"",password:""}),[error,setError]=useState(""),[busy,setBusy]=useState(false);
  async function submit(event){event.preventDefault();setBusy(true);setError("");try{await signUp({...form,full_name:form.full_name||null});router.replace("/dashboard");}catch(e){setError(e.message||"Không thể đăng ký");}finally{setBusy(false);}}
  return <main className="auth-page"><Link href="/" className="brand auth-brand"><span className="brand-mark">V</span> VOLT<span>FLOW</span></Link><section className="auth-panel"><div className="auth-copy"><span className="eyebrow"><i/> SMART CITY ENERGY</span><h1>Bắt đầu<br/>hành trình mới.</h1><p>Tạo tài khoản cư dân để quản lý xe và điều phối sạc hoàn toàn qua AI.</p></div><form className="auth-form" onSubmit={submit}><div><span className="overline">ĐĂNG KÝ</span><h2>Tạo tài khoản cư dân</h2></div>{error&&<div className="alert alert-error">{error}</div>}<label>Họ tên<input value={form.full_name} onChange={e=>setForm({...form,full_name:e.target.value})} autoComplete="name"/></label><label>Email<input type="email" value={form.email} onChange={e=>setForm({...form,email:e.target.value})} autoComplete="email" required/></label><label>Mật khẩu<input type="password" minLength="8" value={form.password} onChange={e=>setForm({...form,password:e.target.value})} autoComplete="new-password" required/></label><button className="button button-primary button-full" disabled={busy}>{busy?"Đang tạo…":"Đăng ký →"}</button><p className="form-note">Đã có tài khoản? <Link href="/login" className="text-link">Đăng nhập</Link></p></form></section></main>;
}
