"use client";

import { useEffect,useState } from "react";
import { api } from "@/lib/api/domain";
import { useAuth } from "@/components/providers/AuthProvider";

export default function ProfilePage(){const {user,refresh}=useAuth();const [name,setName]=useState(""),[message,setMessage]=useState(""),[error,setError]=useState("");useEffect(()=>setName(user?.full_name||""),[user]);async function save(e){e.preventDefault();setError("");try{await api.updateMe({full_name:name||null});await refresh();setMessage("Đã cập nhật hồ sơ.");}catch(e){setError(e.message);}}return <><header className="page-header"><div><span className="overline">ACCOUNT</span><h1>Hồ sơ cá nhân</h1><p>Cập nhật thông tin hiển thị của tài khoản.</p></div></header><form className="card form-card" onSubmit={save}>{error&&<div className="alert alert-error">{error}</div>}{message&&<div className="alert alert-success">{message}</div>}<div className="form-grid"><label className="form-field">Email<input value={user?.email||""} disabled/></label><label className="form-field">Vai trò<input value={user?.role||""} disabled/></label><label className="form-field full">Họ tên<input value={name} onChange={e=>setName(e.target.value)}/></label></div><div className="form-actions"><button className="button button-primary">Lưu hồ sơ</button></div></form></>}
