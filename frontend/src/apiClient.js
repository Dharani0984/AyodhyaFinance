import {formatApiError} from './apiError';
import {mapApplicationFieldErrors} from './applicationFieldErrors';

const listeners = new Set();
export function subscribeApiFeedback(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
function publish(event) {
  for (const listener of listeners) listener(event);
}
export function actionLabel(path, payload, method, binary=false) {
  const route=path.split('?')[0].toLowerCase();
  const leaf=route.split('/').at(-1);
  if(binary)return 'Download';
  if(method==='GET')return 'Data refresh';
  if(leaf==='decision' && typeof payload?.approved==='boolean')return payload.approved?'Approval':'Rejection';
  if(/reject/.test(leaf))return 'Rejection';
  if(/approve|publish/.test(leaf))return 'Approval';
  if(/send.back|return|rework/.test(leaf))return 'Send back';
  if(/generate|issue/.test(leaf))return 'Document generation';
  if(/signed.copy|upload|dry.run|bulk/.test(leaf)||payload instanceof FormData)return 'Upload';
  if(/assign|allocate/.test(leaf))return 'Assignment';
  if(/esign|sign|acceptance|stamp/.test(leaf))return 'Signing';
  if(route.includes('/queries'))return 'Query update';
  if(leaf==='login')return 'Sign in';
  if(leaf==='logout')return 'Sign out';
  if(/retry|refresh|status/.test(leaf))return 'Status update';
  if(method==='DELETE')return 'Removal';
  return 'Save';
}
function reference(value,fallback) {
  return typeof value==='string'&&/^[a-zA-Z0-9_-]{1,100}$/.test(value)?value:fallback;
}
function createFailure(data,status,id) {
  const detail=data?.detail&&typeof data.detail==='object'?data.detail:{};
  const ref=reference(id, 'Unavailable');
  const message=status>=500&&detail.code!=='PDF_RENDERER_UNAVAILABLE'?'The service could not complete the request. Please retry.':
    formatApiError(data)||(status===401?'Sign in again to continue.':status===403?'You do not have permission for this action.':'The request could not be completed. Please retry.');
  const failure=new Error(message);
  Object.assign(failure,{status,responseData:data,requestId:ref,field:detail.field||null,
    validationErrors:detail.errors||detail.missing_fields||[]});
  // Never render response bodies, exception messages, paths, tokens or tracebacks.
  if(import.meta.env.DEV)failure.technicalDetails={reference_id:ref,method:null,status,
    exception_summary: /^[A-Za-z_][A-Za-z0-9_]{0,79}$/.test(detail.technical_details?.exception_summary||'')?detail.technical_details.exception_summary:undefined};
  return failure;
}
export async function request(path,payload,method=payload===undefined?'GET':'POST',options={}) {
  method=method.toUpperCase();
  const id=globalThis.crypto?.randomUUID?.()||`${Date.now()}-${Math.random().toString(16).slice(2)}`;
  const label=actionLabel(path,payload,method,options.binary);
  const form=options.form||document.activeElement?.closest?.('form')||null;
  const headers={'X-Request-ID':id};
  if(payload!==undefined&&!(payload instanceof FormData))headers['Content-Type']='application/json';
  let response,data,failure;
  try{
    response=await (options.fetcher||fetch)('/api'+path,{method,headers,credentials:'include',
      body:payload===undefined?undefined:payload instanceof FormData?payload:JSON.stringify(payload)});
    if(response.headers.get('content-type')?.includes('application/json'))data=await response.json().catch(()=>null);
    if(response.status===401&&path!=='/login')window.dispatchEvent(new Event('ayodhya-session-expired'));
    const invalid=options.validate?.(data);
    if(!response.ok||(!options.binary&&data==null&&response.status!==204)||invalid){
      failure=createFailure(data,response.status,reference(response.headers.get('X-Request-ID'),id));
      if(invalid&&!data?.detail)failure.message=invalid;
    }else if(options.binary)data=await response.blob();
  }catch{
    failure=new Error('Unable to reach the service. Check your connection and retry.');
    failure.requestId=id;
    if(import.meta.env.DEV)failure.technicalDetails={reference_id:id,method,status:0};
  }
  if(failure){
    if(failure.technicalDetails)failure.technicalDetails.method=method;
    let fields={};
    try{fields=mapApplicationFieldErrors(failure);}catch{/* malformed error envelope cannot hide the failure */}
    publish({type:'error',text:failure.message,label,referenceId:failure.requestId,failure,fields,form,
      blocking:(method!=='GET'||options.binary)&&(!Object.keys(fields).length||failure.status>=500)});
    throw failure;
  }
  const status=String(data?.status||'').toUpperCase();
  if(method!=='GET'&&['FAILED','ERROR'].includes(status)){
    const resultFailure=createFailure(null,response.status,reference(response.headers.get('X-Request-ID'),id));
    resultFailure.message=`${label} did not complete. Review the returned status and retry if allowed.`;
    if(resultFailure.technicalDetails)resultFailure.technicalDetails.method=method;
    publish({type:'error',text:resultFailure.message,label,referenceId:resultFailure.requestId,failure:resultFailure,blocking:true});
  }else{
    const warning=['BLOCKED','REJECTED'].includes(status)&&label!=='Rejection';
    const pending=status==='PENDING_APPROVAL';
    publish({type:warning?'warning':pending||method==='GET'&&!options.binary?'info':'success',
      text:warning?`${label}: review the returned status before continuing.`:pending?'Request submitted for approval.':`${label} completed.`});
  }
  return data;
}
