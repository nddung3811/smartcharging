"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/domain";

export function useOperatorData(interval=5000){
  const [data,setData]=useState(null),[error,setError]=useState(null),[loading,setLoading]=useState(true);
  const refresh=useCallback(async()=>{if(typeof document!=="undefined"&&document.hidden)return;try{const [stations,sessions,schedules]=await Promise.all([api.stations(false),api.activeSessions(),api.schedules()]);const chargers=stations.flatMap(station=>station.chargers);setData({stations,chargers,sessions,schedules});setError(null);}catch(e){setError(e);}finally{setLoading(false);}},[]);
  useEffect(()=>{refresh();const timer=setInterval(refresh,interval);document.addEventListener("visibilitychange",refresh);return()=>{clearInterval(timer);document.removeEventListener("visibilitychange",refresh);};},[interval,refresh]);
  return {data,error,loading,refresh};
}
