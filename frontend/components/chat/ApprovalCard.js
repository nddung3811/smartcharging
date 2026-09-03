export function ApprovalCard({approval,onDecision,busy}){
  if(!approval)return null; const decided=approval.status;
  const actionLabels={reduce_power:"Giảm công suất",pause_charging:"Tạm dừng sạc",stop_charging:"Dừng phiên sạc",reschedule:"Lập lại lịch"};
  return <aside className="approval-card"><div className="approval-icon">!</div><div><span className="overline">CẦN XÁC NHẬN</span><h3>{actionLabels[approval.action]||"Hành động nhạy cảm"}</h3><p>{approval.message}</p>{decided?<span className={`decision-result ${decided}`}>{decided==="approved"?"Bạn đã đồng ý":"Bạn đã từ chối"}</span>:<div className="approval-actions"><button disabled={busy} className="button button-primary" onClick={()=>onDecision("approve")}>Đồng ý</button><button disabled={busy} className="button button-danger" onClick={()=>onDecision("reject")}>Từ chối</button></div>}</div></aside>;
}
