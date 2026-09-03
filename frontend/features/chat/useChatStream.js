"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE_URL } from "@/lib/api/config";
import { apiRequest, normalizeApiError } from "@/lib/api/client";
import { getAccessToken } from "@/lib/auth/storage";
import { createSSEParser } from "@/lib/sse/parser";
import { locationFromPosition, preferLocation } from "@/lib/location";

const progressLabels = {
  resolve_vehicle: "Đang kiểm tra phương tiện…",
  validate_required_data: "Đang xác nhận thông tin…",
  create_charging_request: "Đang tạo yêu cầu sạc…",
  optimize_charging_request: "Đang lập lịch tối ưu…",
  get_charging_schedule: "Đang lấy lịch sạc…",
  create_approval_request: "Đang chuẩn bị yêu cầu xác nhận…",
  approve_action: "Đang thực thi quyết định…",
  reject_action: "Đang ghi nhận quyết định…",
};

const CONNECTION_TIMEOUT_MS = 15_000;
const STREAM_IDLE_TIMEOUT_MS = 60_000;

export function useChatStream({ onCompleted } = {}) {
  const [conversationId, setConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [progress, setProgress] = useState("");
  const [streamError, setStreamError] = useState("");
  const [pendingApproval, setPendingApproval] = useState(null);
  const [currentLocation, setCurrentLocation] = useState(null);
  const [preferredStationId, setPreferredStationId] = useState("");
  const [maxSearchRadiusKm, setMaxSearchRadiusKm] = useState(10);
  const [selectedVehicleId, setSelectedVehicleId] = useState("");
  const [locationPermissionDenied, setLocationPermissionDenied] = useState(false);
  const controllerRef = useRef(null);

  const appendAssistantMessage = useCallback((content) => {
    setMessages((current) => [
      ...current,
      {
        id: `local-assistant-${crypto.randomUUID()}`,
        role: "assistant",
        content,
        status: "completed",
      },
    ]);
  }, []);

  const abort = useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setIsStreaming(false);
  }, []);
  useEffect(() => abort, [abort]);

  const selectConversation = useCallback(async (id) => {
    abort(); setStreamError(""); setPendingApproval(null);
    if (!id) { setConversationId(null); setMessages([]); return; }
    const [conversation, pending] = await Promise.all([
      apiRequest(`/conversations/${id}`),
      apiRequest(`/chat/${id}/pending-approval`),
    ]);
    setConversationId(id);
    setMessages(conversation.messages.map((message) => ({...message,status:"completed",chargingScheduleId:message.message_metadata?.charging_schedule_id,stationIds:message.message_metadata?.station_ids||[],stationFocusId:message.message_metadata?.station_focus_id||null,mapPresentation:message.message_metadata?.map_presentation||null,verifiedOffers:message.message_metadata?.verified_offers||[],missingFields:message.message_metadata?.missing_fields||[]})));
    setPendingApproval(pending.approval);
  }, [abort]);

  const send = useCallback(async (text) => {
    const content = text.trim();
    if (!content || isStreaming) return;
    controllerRef.current?.abort();
    const controller = new AbortController(); controllerRef.current = controller;
    let connectionTimedOut = false;
    const connectionTimer = setTimeout(() => {
      connectionTimedOut = true;
      controller.abort();
    }, CONNECTION_TIMEOUT_MS);
    const localId = crypto.randomUUID();
    setMessages((current) => [...current,{id:`user-${localId}`,role:"user",content,status:"completed"},{id:`assistant-${localId}`,role:"assistant",content:"",status:"streaming"}]);
    setIsStreaming(true); setStreamError(""); setProgress("Đang kết nối Agent…"); setPendingApproval(null);
    try {
      const response = await fetch(`${API_BASE_URL}/chat/stream`, {
        method:"POST", signal:controller.signal,
        headers:{"Authorization":`Bearer ${getAccessToken()}`,"Content-Type":"application/json"},
        body:JSON.stringify({message:content,...(conversationId?{conversation_id:conversationId}:{}),...(currentLocation?{current_location:currentLocation}:{}),...(preferredStationId?{preferred_station_id:preferredStationId}:{}),...(selectedVehicleId?{selected_vehicle_id:selectedVehicleId}:{}),location_permission_denied:locationPermissionDenied,max_search_radius_km:Number(maxSearchRadiusKm)}),
      });
      clearTimeout(connectionTimer);
      if (!response.ok) {
        const data = await response.json().catch(()=>null);
        throw normalizeApiError(response.status,data);
      }
      if (!response.body) throw new Error("Trình duyệt không hỗ trợ streaming response");
      setProgress("Agent đang xử lý…");
      let terminal = false;
      const parser=createSSEParser(({event,data})=>{
        if(event==="stream_start"){setConversationId(data.conversation_id);setProgress("Agent đang xử lý…");}
        if(event==="token"&&typeof data.text==="string") setMessages(current=>current.map(message=>message.id===`assistant-${localId}`?{...message,content:message.content+data.text}:message));
        if(event==="node_update") setProgress(progressLabels[data.node]||"Đang xử lý…");
        if(event==="approval_required"){
          terminal=true; setPendingApproval({...data,conversationId:data.conversation_id||conversationId}); setProgress("");
          setMessages(current=>current.map(message=>message.id===`assistant-${localId}`?{...message,id:data.message_id||message.id,content:data.message||"Hành động cần bạn xác nhận.",status:"completed"}:message));
        }
        if(event==="message_end"){
          terminal=true; setMessages(current=>current.map(message=>message.id===`assistant-${localId}`?{...message,id:data.message_id||message.id,content:data.message||message.content,status:"completed",chargingScheduleId:data.charging_schedule_id,stationIds:data.station_ids||[],stationFocusId:data.station_focus_id||null,mapPresentation:data.map_presentation||null,verifiedOffers:data.verified_offers||[],missingFields:data.missing_fields||[]}:message));
          setProgress(""); onCompleted?.(data);
        }
        if(event==="error"){terminal=true;throw new Error(data.message||"Luồng phản hồi gặp lỗi");}
      });
      const reader=response.body.getReader(),decoder=new TextDecoder();
      while(true){const {done,value}=await readStreamChunk(reader);if(done)break;parser.feed(decoder.decode(value,{stream:true}));}
      parser.feed(decoder.decode()); parser.end();
      if(!terminal) throw new Error("Kết nối đã đóng trước khi Agent hoàn tất");
    } catch(error) {
      if(connectionTimedOut){
        setStreamError("Không thể kết nối Agent trong 15 giây. Vui lòng thử lại.");
        setMessages(current=>current.map(message=>message.id===`assistant-${localId}`?{...message,content:"Agent chưa thể kết nối. Vui lòng thử lại.",status:"failed"}:message));
      } else if(error.name!=="AbortError"){
        controller.abort();
        setStreamError(error.message||"Không thể nhận phản hồi");
        setMessages(current=>current.map(message=>message.id===`assistant-${localId}`?{...message,content:message.content||"Không thể hoàn tất phản hồi.",status:"failed"}:message));
      }
    } finally { clearTimeout(connectionTimer); setIsStreaming(false); setProgress(""); controllerRef.current=null; }
  },[conversationId,currentLocation,isStreaming,locationPermissionDenied,maxSearchRadiusKm,onCompleted,preferredStationId,selectedVehicleId]);

  const decide = useCallback(async (decision) => {
    if(!pendingApproval||isStreaming)return;
    setIsStreaming(true);setStreamError("");
    try{
      const result=await apiRequest("/chat",{method:"POST",body:{conversation_id:conversationId,resume:{decision}}});
      setMessages(current=>[...current,{id:`decision-${Date.now()}`,role:"user",content:decision==="approve"?"Đồng ý":"Từ chối",status:"completed"},{id:result.message_id,role:"assistant",content:result.answer,status:"completed"}]);
      setPendingApproval(current=>({...current,status:decision==="approve"?"approved":"rejected"}));
      onCompleted?.(result);
    }catch(error){setStreamError(error.message);}finally{setIsStreaming(false);}
  },[conversationId,isStreaming,onCompleted,pendingApproval]);

  const requestLocation = useCallback(() => new Promise((resolve, reject) => {
    if (!navigator.geolocation) { reject(new Error("Trình duyệt không hỗ trợ định vị")); return; }
    navigator.geolocation.getCurrentPosition((position) => {
      const candidate=locationFromPosition(position);
      setCurrentLocation((current) => {
        const location=preferLocation(current,candidate);
        resolve(location); return location;
      });
      setLocationPermissionDenied(false);
    }, reject, {enableHighAccuracy:true,maximumAge:30000,timeout:10000});
  }),[]);
  return {conversationId,messages,isStreaming,progress,streamError,pendingApproval,currentLocation,setCurrentLocation,locationPermissionDenied,setLocationPermissionDenied,preferredStationId,setPreferredStationId,maxSearchRadiusKm,setMaxSearchRadiusKm,selectedVehicleId,setSelectedVehicleId,requestLocation,send,decide,abort,selectConversation,appendAssistantMessage};
}

async function readStreamChunk(reader) {
  let timer;
  try {
    return await Promise.race([
      reader.read(),
      new Promise((_, reject) => {
        timer = setTimeout(
          () => reject(new Error("Agent không gửi dữ liệu trong 60 giây. Vui lòng thử lại.")),
          STREAM_IDLE_TIMEOUT_MS,
        );
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}
