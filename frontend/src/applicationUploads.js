import {request} from './apiClient';

/** Preserve the captured multipart fields and reset only after a valid upload result. */
export async function uploadAndResetForm(form,url,{fetcher,fallback='Upload failed.',body=null}={}){
  if(!form)throw new Error('The upload form is no longer available. Please try again.');
  const data=await request(url.replace(/^\/api(?=\/)/,''),body||new FormData(form),'POST',{
    fetcher,form,validate:result=>{
      if(result?.success===false||result?.status===false||result?.detail||result?.errors?.length)return fallback;
      if(!result||(!result.id&&!(Array.isArray(result.items)&&result.items.length&&result.items.every(item=>item.id))))
        return 'The server returned an invalid upload result. Please retry.';
      return null;
    }
  });
  if(form.isConnected)form.reset();
  return data;
}
