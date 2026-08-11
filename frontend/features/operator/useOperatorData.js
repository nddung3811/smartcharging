"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/domain";

export function useOperatorData(interval=5000){
  const [data,setData]=useState(null),[error,setError]=useState(null),[loading,setLoading]=useState(true);
  const refresh=useCallback(async()=>{if(typeof document!=="undefined"&&document.hidden)return;try{const [chargers,sessions,approvals,grid,telemetry]=await Promise.all([api.availableChargers(),api.activeSessions(),api.pendingApprovals(),api.gridConfig().catch(()=>null),api.gridTelemetry().catch(()=>null)]);setData({chargers,sessions,approvals,grid,telemetry});setError(null);}catch(e){setError(e);}finally{setLoading(false);}},[]);
  useEffect(()=>{refresh();const timer=setInterval(refresh,interval);document.addEventListener("visibilitychange",refresh);return()=>{clearInterval(timer);document.removeEventListener("visibilitychange",refresh);};},[interval,refresh]);
  return {data,error,loading,refresh};
}
