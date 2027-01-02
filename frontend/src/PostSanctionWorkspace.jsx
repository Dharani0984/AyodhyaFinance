import CaseOverlayDialog from './CaseOverlayDialog.jsx';
import {GuardedAction} from './WorkflowUI.jsx';
import React, {useEffect, useId, useMemo, useRef, useState} from 'react';
import {formatDate, formatIndianAmount} from './formatters';
import VerificationChecklist from './VerificationChecklist';
import FloatingStepStatus from './FloatingStepStatus.jsx';
import {SigningDocumentsPopup,SigningPreview,SigningStatus,signingStatus,ReadOnlySigningDocuments} from './SigningDocuments.jsx';
import {FileText} from 'lucide-react';

const API='/los/post-sanction';
const POSTOPS_CHECKS=[['sanction_terms','Sanction terms match'],['kfs','KFS verified'],['fee_breakup','Fee breakup matches'],['sanction_acceptance','Accepted Sanction evidence verified'],['parties','All parties match'],['schedule','Repayment schedule matches']];
const QC_REWORK_ORDER=['Agreement Generation','Agreement Verification','eSign','eNACH Mandate','Pre-disbursement Clearance'];
// Compare ordinary non-negative decimal policy amounts without binary rounding.
function compareMoney(left,right){
  const parse=value=>String(value??'').match(/^(\d+)(?:\.(\d+))?$/);
  const a=parse(left),b=parse(right);
  if(!a||!b)return null;
  const scale=Math.max((a[2]||'').length,(b[2]||'').length);
  const units=parts=>BigInt(parts[1]+(parts[2]||'').padEnd(scale,'0'));
  return units(a)<units(b)?-1:units(a)>units(b)?1:0;
}


export default function PostSanctionWorkspace({request,applicationId,stage,step,session,onUpdated,onNavigateStep,onOpenQueries,canNavigateCurrent=true,queryRevision=0}) {
  const [data,setData]=useState(null); const [agreementReadiness,setAgreementReadiness]=useState(null); const [readinessRevision,setReadinessRevision]=useState(0); const [options,setOptions]=useState({});
  const [busy,setBusy]=useState(false); const [error,setError]=useState(''); const [notice,setNotice]=useState('');
  const [packReadiness,setPackReadiness]=useState(null);
  const [fixedReadiness,setFixedReadiness]=useState(null);
  const [packPreview,setPackPreview]=useState(null);
  const previewEpoch=useRef(0);
  const acceptanceReasonId=useId();
  const [checks,setChecks]=useState({}); const [remarks,setRemarks]=useState('');
  const [form,setForm]=useState({});
  const roleCodes=data?.roles||session?.role_codes||[];
  const isCurrent=!data?.stage_move_open&&stage===data?.stage&&step===data?.sub_stage;
  const isAdmin=roleCodes.some(role=>['ADMIN','SUPER_ADMIN'].includes(role));
  const stepConfig=useMemo(()=>data?.flow?.stages?.find(row=>row.label===stage)?.steps?.find(row=>row.label===step),[data,stage,step]);
  const stepRoles=Array.isArray(stepConfig?.owner_role)?stepConfig.owner_role:[stepConfig?.owner_role].filter(Boolean);
  const ownerRole=stepRoles.some(role=>!['ADMIN','SUPER_ADMIN'].includes(String(role).toUpperCase())&&roleCodes.includes(String(role).toUpperCase()));
  const closed=['Completed','Rejected','Cancelled','Declined','Lapsed','Expired'].includes(data?.status);
  const access=data?.sanction_access;
  const currentSanctionAllowed=step==='Sanction Decision'
    ? Boolean(access?.['los.sanction.submit']||access?.['los.sanction.approve'])
    : Boolean(access?.['los.sanction.acceptance']);
  const pinnedOwner=data?.state?.sanction?.workflow_owner_id||(stage==='Sanction'?data?.assignee_user_id:null);
  const currentActor=data?.actor_id??session?.user_id??session?.id;
  const ownerMatches=!pinnedOwner||(Number(pinnedOwner)===Number(currentActor)&&Number(data?.assignee_user_id)===Number(pinnedOwner));
  const requiresOwner=['Post-Ops','Disbursal','Sanction'].includes(stage)&&!['Disbursement Approval','Sanction Decision','eNACH Mandate'].includes(step);
  const canAct=(!requiresOwner||ownerMatches)&&!closed&&isCurrent&&(stage==='Sanction'&&access
    ? currentSanctionAllowed
    : (ownerRole||isAdmin&&!roleCodes.includes('SUPER_ADMIN')));
  const state=data?.state||{};
  const isSanction=stage==='Sanction';
  const isDecision=isSanction&&step==='Sanction Decision';
  const isOrder=isSanction&&step==='Sanction Order + KFS';
  const fixedProduct=data?.product_code==='PERSONAL_EMPLOYEE';
  const issuedDocs=data?.issued_sanction_documents||[];
  const needsRegeneration=Boolean(data?.sanction_document_refresh_required);
  const reviewed=Boolean(data?.sanction_documents_reviewed)&&!needsRegeneration;
  const executionConfig=data?.sanction_execution_configuration;
  const liveExecution=state.sanction?.signdesk_execution;
  const executionLanguage=liveExecution?.language||state.sanction?.manual_document_language||state.sanction?.document_language||form.document_language||'English';
  const consolidated=state.sanction?.document_mode==='CONSOLIDATED_PACK';
  const configured=state.sanction?.document_mode==='CONFIGURED_TEMPLATES'||consolidated;
  const externalOriginals=state.sanction?.document_mode==='EXTERNAL_APPROVED_PDFS';
  const executionMode=liveExecution?'ESIGN':externalOriginals||consolidated?'SIGNED_COPY':form.mode||(Object.keys(state.sanction?.manual_signed_documents||{}).length||(configured&&issuedDocs.some(doc=>doc.signing_method==='MANUAL'))?'SIGNED_COPY':'ESIGN');
  const executionState=liveExecution?.execution_state||form.execution_state||'';
  const configuredStates=executionConfig?.configured_execution_states;
  const requiresStamp=executionConfig?.requires_stamp!==false;
  const executionStateReady=!requiresStamp||/^[A-Z]{2}$/.test(executionState)&&(!Array.isArray(configuredStates)||configuredStates.includes(executionState));
  const configurationChecks=executionConfig?.configuration_checks||[];
  const mapped=configured||state.sanction?.document_mode==='APPROVED_TEMPLATES'||externalOriginals;
  const manualCopies=state.sanction?.manual_signed_documents||{};
  const executionDocs=issuedDocs.filter(doc=>(!configured||doc.signing_method!=='NONE')&&(doc.language||((doc.template_code||doc.file_name||'').match(/(?:_|-)TE(?:\.pdf)?$/i)?'Telugu':'English'))===executionLanguage);
  const manualPairReady=configured?executionDocs.length>0:executionDocs.length===2&&executionDocs.some(doc=>doc.category==='SANCTION_ORDER')&&executionDocs.some(doc=>doc.category==='KFS');
  const manualAllowed=!configured||executionDocs.every(doc=>['MANUAL','BOTH'].includes(doc.signing_method));
  const digitalAllowed=!consolidated&&(!configured||executionDocs.every(doc=>['DIGITAL','BOTH'].includes(doc.signing_method)));
  const requiredSigners=configured?executionDocs.flatMap(doc=>(doc.signer_roles||[]).map(role=>({key:doc.id+':'+role,title:doc.title,role,display:doc.signers?.find(person=>person.key===role)?.name||role.replaceAll('_',' '),docId:doc.id}))):[];
  const mockSignersReady=!configured||requiredSigners.length>0&&requiredSigners.every(s=>checks['mock_'+s.key]);
  const manualSignersReady=!configured||requiredSigners.length>0&&requiredSigners.every(s=>checks['manual_'+s.key]===manualCopies[s.docId]?.sha256&&manualCopies[s.docId]);
  const manualReady=manualAllowed&&manualPairReady&&manualSignersReady&&executionDocs.every(doc=>manualCopies[doc.id]&&checks['signed_'+doc.id]===manualCopies[doc.id].sha256);
  const acceptance=state.sanction?.customer_acceptance;
  const executedDocs=acceptance?.execution_documents||[];
  const acceptedCopies=acceptance?.signed_documents||executedDocs;
  const acceptedSourceIds=new Set(acceptedCopies.map(doc=>doc.source_document_id).filter(Boolean));
  const acceptedOriginals=acceptedSourceIds.size?issuedDocs.filter(doc=>acceptedSourceIds.has(doc.id)):
    acceptance?.document_language?issuedDocs.filter(doc=>(doc.language||((doc.template_code||doc.file_name||'').match(/(?:_|-)TE(?:\.pdf)?$/i)?'Telugu':'English'))===acceptance.document_language):[];
  const displayedIssuedDocs=acceptance?acceptedOriginals:issuedDocs;
  const historicalDocs=acceptance?issuedDocs.filter(doc=>!acceptedOriginals.some(original=>original.id===doc.id)):[];
  const agreement=state.agreement||{};
  const configuredAgreement=agreement.configured_documents||[];
  const requestedChecks=data?.agreement_verification_checks||data?.settings?.agreement_verification_checks||POSTOPS_CHECKS.slice(0,4).map(([code])=>code);
  const checkCodes=requestedChecks.map(code=>code==='signatures'?'sanction_acceptance':code);
  const agreementChecks=[...new Set([...checkCodes,...(configuredAgreement.length?['parties','schedule']:[])])].map(code=>[code,POSTOPS_CHECKS.find(([key])=>key===code)?.[1]||code.replaceAll('_',' ')]);
  const postOps=stage==='Post-Ops';
  const mandate=state.enach||{};
  const mandateBank=data?.enach_configuration?.bank||{};
  const mandateAccount=form.account_reference??(mandateBank.last_four?'TEST-'+mandateBank.last_four:'');
  const mandateOwner=pinnedOwner||data?.assignee_user_id;
  const canManageMandate=canAct&&Boolean(mandateOwner)&&Number(mandateOwner)===Number(currentActor)&&Number(data?.assignee_user_id)===Number(mandateOwner);
  const mandateReady=data?.enach_configuration?.mock_ready===true;
  const mandateEMI=Number(agreement.schedule?.emi)>0&&state.esign?.status==='SUCCESS';
  const mandateBlocked=busy||!mandateReady||!canManageMandate||!mandateEMI;
  const mandateReferenceValid=mandateAccount.trim().length>=4&&(!mandateBank.last_four||mandateAccount.trim().endsWith(mandateBank.last_four));
  const openPreDisbursalConditions=(data?.conditions||[]).filter(item=>item.condition_type==='PRE_DISBURSAL'&&!['SATISFIED','SUPERSEDED'].includes(item.status));
  const clearanceReady=state.esign?.status==='SUCCESS'&&(state.enach?.status==='SUCCESS'||state.fallback_payment?.status==='APPROVED')&&!openPreDisbursalConditions.length;
  const clearanceReason=state.esign?.status!=='SUCCESS'?'Complete required agreement signatures.':state.enach?.status!=='SUCCESS'&&state.fallback_payment?.status!=='APPROVED'?'Complete a successful mandate or approved fallback.':openPreDisbursalConditions.length?'Complete outstanding Credit conditions.':'';
  const conditionOwner=item=>roleCodes.includes(item.owner_role)||isAdmin;

  const reviewComplete=(mapped?issuedDocs.length>0:issuedDocs.length===4)&&issuedDocs.every(doc=>doc.id&&doc.sha256&&checks['doc_'+doc.id]);
  const fixedScreen=fixedProduct&&isSanction&&(isOrder||step==='Customer Acceptance')&&Boolean(state.sanction)&&!acceptance&&!liveExecution&&(consolidated||!Object.keys(manualCopies).length);
  const canReview=!closed&&ownerMatches&&data?.stage==='Sanction'&&data?.sub_stage==='Customer Acceptance'&&Boolean(data?.sanction_access?.['los.sanction.acceptance']??ownerRole);
  const docUrl=doc=>`/api/branches/${data.branch_id}/cases/${encodeURIComponent(data.application_number)}/documents/${doc.id}/download`;
  const [preview,setPreview]=useState(null);
  const [restoreId,setRestoreId]=useState(null);
  const [invitations,setInvitations]=useState(null);
  useEffect(()=>{setPreview(null);setRestoreId(null);setInvitations(null);setPackReadiness(null);setChecks({});setRemarks('');setForm({});},[applicationId,stage,step]);
  useEffect(()=>{setPackReadiness(null);setPackPreview(null);return ()=>{previewEpoch.current+=1;};},[applicationId,stage,step,form.issue_language,form.separate_kfs]);
  useEffect(()=>()=>{if(packPreview?.url)URL.revokeObjectURL(packPreview.url);},[packPreview?.url]);
  const packLanguage=form.issue_language||state.sanction?.document_language||'English';
  async function checkPackReadiness(){
    const epoch=++previewEpoch.current;
    setBusy(true);setPackReadiness(null);setPackPreview(null);
    try{
      const result=await request(`${API}/cases/${applicationId}/sanction/documents/consolidated-readiness?document_language=${encodeURIComponent(packLanguage)}&separate_kfs=${!!form.separate_kfs}`);
      if(epoch===previewEpoch.current)setPackReadiness(result);
    }catch(failure){
      if(epoch===previewEpoch.current)setPackReadiness({ready:false,message:failure.message||'Could not check the agreement. Refresh and retry.'});
    }finally{setBusy(false);}
  }
  async function renderPackPreview(slot){
    const epoch=++previewEpoch.current;
    setBusy(true);setError('');setPackPreview(null);
    try{
      const result=await request(`${API}/cases/${applicationId}/sanction/documents/consolidated-preview?slot=${encodeURIComponent(slot)}&document_language=${encodeURIComponent(packLanguage)}&separate_kfs=${!!form.separate_kfs}`);
      if(epoch!==previewEpoch.current)return;
      if(!result.review_only||!result.pdf_base64)throw new Error('Preview unavailable. Refresh the readiness check.');
      const bytes=Uint8Array.from(atob(result.pdf_base64),c=>c.charCodeAt(0));
      setPackPreview({url:URL.createObjectURL(new Blob([bytes],{type:'application/pdf'})),name:result.file_name,pages:result.page_count,hash:result.sha256});
    }catch(failure){if(epoch===previewEpoch.current)setError(failure.message||'Could not render the review PDF.');}finally{setBusy(false);}
  }
  const sanctionExpired=Boolean(state.sanction?.valid_until&&new Date(`${state.sanction.valid_until}T23:59:59`)<new Date());
  // The simple two-document screen uses the same server readiness gate as issuance.
  // Bind readiness to the current case response and language; never reuse stale results.
  const fixedReadinessCurrent=fixedReadiness?.forData===data&&fixedReadiness?.language===packLanguage&&fixedReadiness?.revision===readinessRevision?fixedReadiness.result:null;
  useEffect(()=>{
    if(!fixedScreen||!canReview||sanctionExpired)return;
    let active=true;
    request(`${API}/cases/${applicationId}/sanction/documents/consolidated-readiness?document_language=${encodeURIComponent(packLanguage)}&separate_kfs=false`)
      .then(result=>{if(active)setFixedReadiness({forData:data,language:packLanguage,revision:readinessRevision,result});})
      .catch(failure=>{if(active)setFixedReadiness({forData:data,language:packLanguage,revision:readinessRevision,result:{ready:false,execution_enabled:false,message:failure.message||'Could not check document readiness. Refresh and retry.'}});});
    return()=>{active=false;};
  },[fixedScreen,canReview,sanctionExpired,applicationId,data,packLanguage,readinessRevision,request]);
  const fixedIssueReady=fixedReadinessCurrent?.ready===true&&fixedReadinessCurrent?.execution_enabled===true;
  const fixedBlocker=!fixedReadinessCurrent?'Checking document readiness…':fixedIssueReady?'':(fixedReadinessCurrent.execution_blockers||[]).join(' · ')||fixedReadinessCurrent.message||'Document readiness could not be confirmed. Refresh and retry.';


  // Explanations follow the existing gates; neither changes approval or upload permissions.
  const acceptanceBaseReason=busy?'An action is in progress.':sanctionExpired?'Sanction has expired. Send it for re-approval.':needsRegeneration?'Case data changed. Generate Sanction Order again.':!reviewed?'Review the issued documents first.':'';
  const attestationReason=acceptanceBaseReason||(!manualAllowed?'The approved policy requires digital signing.':'');
  const manualUploadReason=doc=>attestationReason||(!manualPairReady?'Generate every required original PDF first.':checks['attest_upload_'+doc.id]!==doc.sha256?'Confirm the signed copy and required signatures above to enable upload.':consolidated&&doc.estamp&&!form['stamp_ref_'+doc.id]?.trim()?'Enter the verified physical stamp reference.':'');
  const finalAcceptanceReason=acceptanceBaseReason||(liveExecution?'Vendor signing is already in progress.':executionMode==='SIGNED_COPY'?(!manualAllowed?'The approved policy requires digital signing.':!manualPairReady?'Generate every required original PDF first.':executionDocs.some(doc=>!manualCopies[doc.id])?'Upload every required signed PDF first.':!manualSignersReady?'Verify each required signer against the uploaded PDFs.':!manualReady?'Confirm each uploaded signed PDF against its reviewed original.':''):executionMode==='ESIGN'?(!digitalAllowed?'The approved policy does not permit digital signing for all documents.':!manualPairReady?'Generate every required original PDF first.':Object.keys(manualCopies).length>0?'Manual signed copies already exist. Review the originals before changing signing mode.':!executionConfig?.ready?'Signing configuration is not ready.':!form.confirm_mock?'Confirm that MOCK signing is test-only.':!mockSignersReady?'Confirm each required test signer.':''):'');
  // Present the actual issuance/start predicates without changing the server contract.
  const busyReason=busy?'An action is in progress.':'';
  const expiryReason=sanctionExpired?'Sanction has expired. Obtain re-approval first.':'';
  const reissueReasonMissing=(form.reissue_reason||'').trim().length<2;
  const reissueRequired=issuedDocs.length>0;
  const reissueReason='Enter a re-issue reason (at least two characters).';
  const issueReason=busyReason||expiryReason||(Object.keys(manualCopies).length>0&&reissueReasonMissing?reissueReason:'');
  const consolidatedIssueReason=busyReason||expiryReason||(liveExecution?'Provider execution already exists. Reconcile the current signing request before issuing.':!packReadiness?.execution_enabled?'Final issuance is blocked until signing requirements and the approved schedule are complete.':reissueRequired&&reissueReasonMissing?reissueReason:'');
  const importReason=busyReason||(!form.external_order?'Choose the external Sanction Order PDF.':!form.external_kfs?'Choose the external KFS PDF.':(form.external_reference||'').trim().length<2?'Enter the company approval reference.':(form.external_reason||'').trim().length<2?'Enter an import reason (at least two characters).':!form.external_confirm?'Confirm the company-approved unsigned documents and matching terms.':'');
  const restoreReason=busyReason||(!form.restore_file?'Choose the exact original backup PDF.':(form.restore_reason||'').trim().length<2?'Enter a restoration reason (at least two characters).':'');
  const stateReason=liveExecution?'The execution state is locked to the existing provider request.':!executionConfig?.start_ready?'SignDesk UAT configuration is not ready.':'';
  const uatStartReason=busyReason||expiryReason||(liveExecution&&liveExecution.status!=='STAMP_PENDING'?'A provider request already exists. Reconcile its reference; do not start a duplicate.':!digitalAllowed?'The approved policy does not permit digital signing for all documents.':!executionConfig?.start_ready?'SignDesk UAT configuration is not ready. Review the configuration checks.':!reviewed?'Review the issued documents first.':!manualPairReady?'Generate every required original PDF first.':Object.keys(manualCopies).length>0?'Manual signed copies already exist. Review the originals before changing signing mode.':!executionStateReady?'Select an approved execution state.':!form.confirm_uat?'Confirm the use of test customer data and applicable stamp duty.':'');
  async function load(){
    try {const detail=await request(`${API}/cases/${applicationId}`);setData(detail);setOptions(await request(`${API}/cases/${applicationId}/options`));}
    catch(failure){setError(failure.message);}
  }
  useEffect(()=>{if(applicationId)load();},[applicationId,queryRevision]);
  function refreshAgreementReadiness(){
    setAgreementReadiness(null);
    setReadinessRevision(current=>current+1);
  }
  useEffect(()=>{
    setAgreementReadiness(null);
    if(!applicationId||stage!=='Post-Ops'||step!=='Agreement Generation'||!canAct||consolidated)return;
    let active=true;
    request(`${API}/cases/${applicationId}/agreement/readiness`).then(result=>{if(active)setAgreementReadiness(result);}).catch(failure=>{if(active)setAgreementReadiness({ready:false,message:failure.message});});
    return()=>{active=false;};
  },[applicationId,stage,step,canAct,consolidated,readinessRevision,queryRevision]);
  const invitationDocket=liveExecution?.docket_id||(liveExecution?.signers?.length&&liveExecution.reference);
  useEffect(()=>{
    if(!invitationDocket||!canReview||step!=='Customer Acceptance')return;
    let active=true;
    setInvitations(null);
    request(`${API}/cases/${applicationId}/sanction/signdesk/invitations`).then(result=>{if(active)setInvitations(result);}).catch(failure=>{if(active)setError(failure.message);});
    return()=>{active=false;};
  },[applicationId,invitationDocket,canReview,step]);
  async function refreshInvitations(){
    setError('');setBusy(true);
    try{setInvitations(await request(`${API}/cases/${applicationId}/sanction/signdesk/invitations`));}
    catch(failure){setError(failure.message);}
    finally{setBusy(false);}
  }

  async function post(path,payload={}){setBusy(true);setError('');setNotice('');try{const result=await request(`${API}/cases/${applicationId}/${path}`,payload,'POST');setNotice((path==='enach'||path==='enach/refresh')&&result?.status==='PENDING'?'Test mandate pending. Check authorization status.':path==='enach/refresh'&&result?.status==='FAILED'?'Test mandate failed. Retry or request fallback.':path==='enach/refresh'&&result?.status==='SUCCESS'?'Test mandate completed. Proceed to clearance.':result?.status==='ALREADY_ISSUED'?'Current original PDFs are already issued. No duplicate documents created.':result?.status==='UPLOADED_ACCEPTANCE_BLOCKED'?(result.message||'Signed PDF saved. Complete acceptance requirements and retry.'):result?.status==='SIGNING_PENDING'?(path.startsWith('agreement/')?'Document completed. Finish the remaining required documents.':'Signing invitations created. Copy the individual links to share with the intended signers.'):result?.status==='STAMP_PENDING'?'Stamp request accepted. Waiting for the provider.':result?.next_stage==='Post-Ops'?'Signed documents verified. Application moved to Post-Ops.':'Saved successfully.');await load();await onUpdated?.();return result;}catch(failure){await load();setError(failure.message);return null;}finally{setBusy(false);}}
  function val(key,value){setForm(current=>({...current,[key]:value}));}
  function check(code,value){setChecks(current=>({...current,[code]:value}));}
  const submit=(path,payload)=>post(path,{...payload,remarks:payload?.remarks||remarks||'Reviewed'});
  const pendingApproval=(data?.approvals||[]).find(item=>item.approval_type==='SANCTION'&&item.status==='PENDING');
  const pendingDisbursement=(data?.approvals||[]).find(item=>item.approval_type==='DISBURSEMENT'&&item.status==='PENDING');

  const actorId=data?.actor_id??session?.user_id??session?.id;
  const isMaker=approval=>actorId!=null&&Number(approval?.maker_id)===Number(actorId);
  const terms=state.sanction||pendingApproval?.proposed||data?.approved_credit_terms;
  const validRemarks=remarks.trim().length>=2;
  const qc=state.qc||{};
  const qcChecks=data?.qc_checks||data?.templates?.QC_CHECKLIST||[];
  const qcAllConfirmed=qcChecks.length>0&&qcChecks.every(item=>checks[item.code]===true);
  const qcLiveMandate=state.enach?.status==='SUCCESS'&&state.enach?.mode!=='MOCK';
  const qcReworkTargets=(data?.flow?.stages?.find(row=>row.label==='Post-Ops')?.steps||[])
    .filter(row=>QC_REWORK_ORDER.includes(row.label)).map(row=>{
      const rank=QC_REWORK_ORDER.indexOf(row.label);
      return {label:row.label,reason:rank<=2&&consolidated?'Consolidated agreement was signed in Sanction; request authorized case-data correction or fresh sanction.':rank<=3&&qcLiveMandate?'A live mandate must be reconciled before this rework.':''};
    });
  const qcTarget=qcReworkTargets.find(row=>row.label===form.failed_step);
  const qcReasons=options.qc_reasons||[];
  const qcQueryReason=data?.open_query_count>0?'Clear the outstanding case queries before advancing QC.':'';
  const qcOwnerConflict=Boolean(pinnedOwner&&Number(pinnedOwner)===Number(actorId));
  const qcChecklistReason=busyReason||(!qcChecks.length?'No QC checklist is configured. Ask the policy administrator to configure it.':qcOwnerConflict?'QC must be performed by a different employee from the workflow owner.':state.step_state?.['Pre-disbursement Clearance']!=='Completed'?'Post-Ops clearance must be completed before QC.':qcQueryReason||(!qcAllConfirmed&&!qcReworkTargets.some(row=>!row.reason)?'No eligible Post-Ops rework step is available. Resolve the signing or mandate restrictions.':!qcAllConfirmed&&!qcTarget?'Select a Post-Ops rework step.':!qcAllConfirmed&&qcTarget?.reason?qcTarget.reason:!qcAllConfirmed&&!qcReasons.some(item=>item.code===form.reason_code)?'Select an active QC rework reason.':!validRemarks?'Enter QC remarks (at least two characters).':''));
  const qcCheckerConflict=[pinnedOwner,state.postops_maker_id,state.qc_maker_id].some(id=>id!=null&&Number(id)===Number(actorId));
  const qcApprovalReason=busyReason||(roleCodes.includes('SUPER_ADMIN')?'Super Admin cannot approve QC.':actorId==null?'An authenticated QC checker is required.':qcCheckerConflict?'QC requires a different authorized checker.':qc.status!=='PASSED'?'QC checklist must pass first.':!qc.evidence_hash?'Repeat QC review: the checklist has no recorded evidence hash.':qcQueryReason||(!validRemarks?'Enter approval remarks (at least two characters).':''));

  const bank=state.bank_verification||{};
  const netAmount=state.fee_breakup?.net_disbursal;
  const payout=state.payout||{};
  const payoutProposal=state.disbursement_request||{};
  const payoutApproval=state.disbursement_approval||{};
  const payoutQueryReason=data?.open_query_count>0?'Clear the outstanding case queries before advancing Disbursal.':'';
  const disbursalQCReason=qc.status!=='PASSED'||!qc.approved_by||!qc.evidence_hash?'Independent QC approval with recorded evidence is required.':'';
  const payoutConfigReason=data?.payout_configuration?.mock_ready!==true?'MOCK payout is not enabled in this environment.':'';
  const uncertainPayout=['SUCCESS','PENDING','TIMEOUT'].includes(payout.status);
  const maskedBankReference=bank.account_reference?'•••• '+String(bank.account_reference).slice(-4):'';
  const bankReady=Boolean(bank.verified_by&&bank.beneficiary_name?.length>=2&&bank.account_reference?.length>=4&&bank.ifsc?.length>=4);
  const bankFields={beneficiary_name:form.beneficiary_name??bank.beneficiary_name??'',account_reference:form.account_reference??bank.account_reference??'',ifsc:form.ifsc??bank.ifsc??''};
  const bankSaveReason=(_item,{choice})=>busyReason||payoutConfigReason||disbursalQCReason||payoutQueryReason||
    (bankFields.beneficiary_name.trim().length<2?'Enter the account holder name (at least two characters).':bankFields.account_reference.trim().length<4?'Enter the account reference (at least four characters).':bankFields.ifsc.trim().length<4?'Enter the IFSC (at least four characters).':choice!=='Verified'&&!(options.bank_verification_reasons||[]).some(item=>item.code===form.override_reason_code)?'Choose an active override reason.':'');
  const modeBands=Array.isArray(options.payment_mode_rules)?options.payment_mode_rules:options.payment_mode_rules?.bands;
  const positiveNet=compareMoney(netAmount,'0')===1;
  const matchesBound=(bound,direction)=>bound==null||[0,direction].includes(compareMoney(netAmount,bound));
  const amountBand=positiveNet&&Array.isArray(modeBands)?modeBands.find(item=>matchesBound(item.min_amount,1)&&matchesBound(item.max_amount,-1)):null;
  const allowedModes=Array.isArray(amountBand?.modes)?[...new Set(amountBand.modes)]:[];
  const payoutTermsReason=proposal=>disbursalQCReason||(!positiveNet||compareMoney(proposal?.amount,netAmount)!==0?'Requested payout must match the approved net disbursal amount.':!bankReady||['beneficiary_name','account_reference','ifsc'].some(key=>proposal?.[key]!==bank[key])?'Approved beneficiary must match verified bank details.':'');
  const requestReason=busyReason||(uncertainPayout?'Reconcile the existing payout before requesting another payment.':payoutConfigReason||disbursalQCReason||payoutQueryReason||(!positiveNet?'An approved net disbursal amount is required.':!bankReady?'Verified bank details are required.':!allowedModes.length?'No approved payment mode covers this net disbursal amount.':!allowedModes.includes(form.payment_mode)?'Choose an approved payment mode.':!form.disbursement_date?'Choose a disbursement date.':!validRemarks?'Enter disbursement remarks (at least two characters).':''));
  const checkerReason=busyReason||(actorId==null?'An authenticated checker is required.':roleCodes.includes('SUPER_ADMIN')?'Super Admin cannot approve or reject disbursement.':isMaker(pendingDisbursement)?'The maker cannot decide their own request.':!roleCodes.includes(pendingDisbursement?.proposed?.authority_role)?'A different officer with the approved authority is required.':payoutQueryReason||payoutTermsReason(pendingDisbursement?.proposed)||(!validRemarks?'Enter approval comment (at least two characters).':''));
  const rejectReason=checkerReason||(!(options.disbursement_reasons||[]).some(item=>item.code===form.reason_code)?'Choose a rejection reason.':'');
  const executeReason=busyReason||(payout.status==='SUCCESS'?'Payout is already recorded. Do not pay again.':['PENDING','TIMEOUT'].includes(payout.status)?'Payout is uncertain; reconcile the existing attempt before retrying.':!ownerRole||roleCodes.includes('SUPER_ADMIN')?'Only an authorized payout officer may execute.':payoutConfigReason||payoutQueryReason||(payoutApproval.status!=='APPROVED'?'Approved disbursement request is required.':!state.payout_idempotency_key||payoutProposal.idempotency_key!==state.payout_idempotency_key||!payoutApproval.proposal_hash?'Request independent re-approval: payout binding is missing or changed.':payoutTermsReason(payoutProposal)||(!validRemarks?'Enter payout remarks (at least two characters).':'')));
  const canSubmitSanction=!data?.stage_move_open&&(access?Boolean(access['los.sanction.submit']):canAct);
  const canApproveSanction=!data?.stage_move_open&&(access?Boolean(access['los.sanction.approve']):canAct);
  const singleApproval=Boolean(access?.['los.sanction.single_approval']&&canSubmitSanction&&canApproveSanction);
  const canAcceptSanction=access?Boolean(access['los.sanction.acceptance']):canAct;
  async function uploadSignedFile(doc,event){
    const file=event.target.files?.[0];
    if(!file)return;
    const upload=new FormData();
    upload.append('file',file);upload.append('confirm_upload','true');upload.append('original_sha256',doc.sha256);
    if(consolidated&&doc.estamp)upload.append('stamp_reference',form['stamp_ref_'+doc.id].trim());
    check('attest_upload_'+doc.id,false);check('signed_'+doc.id,false);
    for(const signer of requiredSigners.filter(s=>s.docId===doc.id))check('manual_'+signer.key,false);
    event.target.value='';
    await post('sanction/documents/'+doc.id+'/signed-copy?document_language='+encodeURIComponent(executionLanguage),upload);
  }
  async function generateSanctionOrder(){
    if(busy||!canReview||sanctionExpired||liveExecution||!fixedIssueReady)return;
    if(Object.keys(manualCopies).length&&!window.confirm('Regeneration supersedes current signed uploads. Keep them in history and generate fresh originals?'))return;
    const result=await post('sanction/documents/consolidated-issue',{document_language:packLanguage,separate_kfs:false,
      ...(issuedDocs.length?{reissue_reason:'Sanction officer requested regeneration of current approved loan documents'}:{})});
    if(result){setChecks({});setForm({});setPreview(null);}
  }
  const fixedRows=[{slot:'agreement',label:'Loan Agreement',description:'Includes KFS and repayment schedule'},
    {slot:'insurance',label:'Insurance',description:'Only when the customer opted for insurance'}];
  // A historic separate KFS must not disappear before regeneration or audit.
  if(consolidated&&issuedDocs.some(doc=>doc.slot==='kfs'))fixedRows.push({slot:'kfs',label:'KFS (earlier separate issue)',description:'Included in Agreement on next generation'});
  const fixedCanUpload=canReview&&!sanctionExpired&&!needsRegeneration&&reviewed&&manualAllowed;
  const readOnlySigning=(fixedProduct||consolidated)&&!fixedScreen&&Boolean(state.sanction)&&
    (postOps||isSanction&&(isOrder||step==='Customer Acceptance')&&Boolean(acceptance));
  const signingOriginals=acceptance?acceptedOriginals:issuedDocs;
  const signingRows=signingOriginals.map(doc=>{
    const signed=acceptance?acceptedCopies.find(copy=>copy.source_document_id===doc.id):manualCopies[doc.id];
    return {key:'original-'+doc.id,label:doc.title||doc.file_name||doc.category,original:doc,signed,
      status:signingStatus({original:doc,signed,accepted:Boolean(acceptance),simulated:acceptance?.simulated,outdated:needsRegeneration,reviewed})};
  });
  // Legacy acceptance records may have a saved PDF but no source linkage.
  if(acceptance)for(const copy of acceptedCopies.filter(copy=>!signingOriginals.some(doc=>doc.id===copy.source_document_id))){
    signingRows.push({key:'copy-'+copy.id,label:copy.title||copy.file_name||'Accepted document',signed:copy,description:'Original not linked in this record',
      status:signingStatus({signed:copy,accepted:true,simulated:acceptance.simulated,outdated:needsRegeneration})});
  }

  const manualPanel=executionMode==='SIGNED_COPY'&&<div className="entry">
      <h3>Manual signing</h3>{externalOriginals&&<p>Externally issued documents must be physically signed and verified.</p>}<p>Download each PDF, obtain physical signatures and applicable stamp evidence, then confirm and upload. LOS attempts to move the case to Post-Ops when all required uploads are complete. SignDesk is not required.</p>
      {!manualPairReady&&<p role="alert">Generate and review all applicable Sanction documents before signing.</p>}{!manualAllowed&&<p role="alert">The approved policy requires digital signing for one or more documents. Ask the product administrator to approve a policy allowing manual signing if appropriate.</p>}
      {!fixedScreen&&<button type="button" onClick={()=>onNavigateStep?.('Sanction Order + KFS')}>Review or re-issue approved PDFs</button>}
      {!mapped&&<label>Customer document language<select disabled={Object.keys(manualCopies).length>0} value={executionLanguage} onChange={e=>val('document_language',e.target.value)}><option>English</option><option>Telugu</option></select></label>}
      <p role="status">{executionDocs.filter(doc=>manualCopies[doc.id]).length} of {executionDocs.length} signed PDFs uploaded</p>
      {executionDocs.map(doc=><article key={doc.id} className="sanction-document-card"><strong>{doc.title||doc.category}</strong><a href={docUrl(doc)} target="_blank" rel="noopener noreferrer">Original reviewed PDF</a><a href={docUrl(doc)} download={doc.file_name||'document.pdf'}>Download {configured?(doc.title||doc.category):(doc.category==='KFS'?'KFS':'Sanction Order')} PDF</a>
        {doc.signer_roles?.length>0&&<small>Required signers: {doc.signers?.map(person=>person.name+' ('+person.role+')').join(', ')||doc.signer_roles.join(', ')}</small>}{consolidated&&doc.estamp&&<label>Verified physical stamp reference<input value={form['stamp_ref_'+doc.id]||''} maxLength={160} onChange={e=>val('stamp_ref_'+doc.id,e.target.value)}/><small>Required: approved duty ₹{doc.stamp_rule?.amount}</small></label>}
        <label className="check-row"><input type="checkbox" disabled={busy||sanctionExpired||!reviewed||!manualAllowed} aria-describedby={attestationReason?acceptanceReasonId+'-attest-'+doc.id:undefined} checked={checks['attest_upload_'+doc.id]===doc.sha256} onChange={e=>check('attest_upload_'+doc.id,e.target.checked?doc.sha256:false)}/>I have compared the signed PDF with this original and verified every required signature and applicable stamp.</label>{attestationReason&&<small id={acceptanceReasonId+'-attest-'+doc.id} className="form-disabled-reason">{attestationReason}</small>}
        <label>Upload signed PDF<input type="file" accept="application/pdf,.pdf" disabled={busy||sanctionExpired||!reviewed||!manualPairReady||!manualAllowed||checks['attest_upload_'+doc.id]!==doc.sha256||(consolidated&&doc.estamp&&!form['stamp_ref_'+doc.id]?.trim())} aria-describedby={manualUploadReason(doc)?acceptanceReasonId+'-upload-'+doc.id:undefined} onChange={e=>uploadSignedFile(doc,e)}/></label>{manualUploadReason(doc)&&<small id={acceptanceReasonId+'-upload-'+doc.id} className="form-disabled-reason">{manualUploadReason(doc)}</small>}
        {manualCopies[doc.id]&&<><a href={docUrl(manualCopies[doc.id])} target="_blank" rel="noopener noreferrer">View uploaded signed copy</a>{!fixedScreen&&<><label className="check-row"><input type="checkbox" checked={checks['signed_'+doc.id]===manualCopies[doc.id].sha256} onChange={e=>check('signed_'+doc.id,e.target.checked?manualCopies[doc.id].sha256:false)}/>I compared the original and verified all required signatures and applicable stamp evidence</label>{requiredSigners.filter(s=>s.docId===doc.id).map(s=><label className="check-row" key={s.key}><input type="checkbox" checked={checks['manual_'+s.key]===manualCopies[doc.id].sha256} onChange={e=>check('manual_'+s.key,e.target.checked?manualCopies[doc.id].sha256:false)}/>Verified signature: {s.display}</label>)}</>}</>}
      </article>)}
    </div>;
  // Use the server's active stage/step, not the tab the employee is viewing.
  const currentStep=data?.sub_stage;
  const nextActions={
    'Sanction Decision':pendingApproval?'Review the pending sanction decision with the authorized checker.':'Review Credit-approved terms and issue sanction.',
    'Sanction Order + KFS':'Generate the approved loan documents.',
    'Customer Acceptance':fixedProduct&&!issuedDocs.some(doc=>doc.slot==='agreement')?'Generate Sanction Order to prepare Agreement and applicable Insurance PDFs.':needsRegeneration?'Regenerate the documents after the case correction.':reviewed?'Download, sign and upload every required PDF to complete customer acceptance.':'Review the original PDFs before signing.',
    'Agreement Generation':consolidated?'Review the already accepted Sanction pack; do not generate a duplicate agreement.':'Generate the approved agreement.',
    'Agreement Verification':'Verify terms, parties and repayment schedule against the originals.',
    'eSign':'Complete required signing and stamp evidence.',
    'eNACH Mandate':mandate.status==='PENDING'?'Refresh the pending mandate status.':mandate.status==='FAILED'?'Retry the failed mandate or request the approved fallback.':'Register the mandate for the approved EMI.',
    'Pre-disbursement Clearance':clearanceReason||'Confirm readiness and send to QC.',
    'QC Checklist':'Review each required check and record pass or rework.',
    'QC Approval':'Independent QC checker reviews the recorded checklist.',
    'Bank Verification':'Verify the beneficiary bank account.',
    'Disbursement Request':'Submit the locked net amount for independent approval.',
    'Disbursement Approval':'Independent authorized checker approves or rejects the payout request.',
    'Payout (UTR)':state.payout?.status==='PENDING'||state.payout?.status==='TIMEOUT'?'Reconcile the existing payout; do not submit a second transfer.':'Execute the approved payout and record the UTR.'
  };
  const activeStepConfig=data?.flow?.stages?.find(row=>row.label===data?.stage)?.steps?.find(row=>row.label===currentStep);
  const activeRole=(Array.isArray(activeStepConfig?.owner_role)?activeStepConfig.owner_role:[activeStepConfig?.owner_role]).filter(Boolean).map(role=>String(role).replaceAll('_',' ')).join(' / ');
  const nextActionText=data?.open_query_count>0?'Clear outstanding queries before advancing.':nextActions[currentStep]||'Review the current workflow step.';
  const displayStepStatus=isOrder&&state.sanction&&!reviewed&&!state.sanction.customer_acceptance?'Pending Review':state.step_state?.[step]||(isCurrent?data?.status:'Not reached');
  const displayTat=state.tat_paused_by_query?'TAT paused: outstanding query':state.tat_configuration_required?'TAT unavailable: check branch working hours':state.tat_breached?'TAT breached':state.tat_due_at?`Due ${formatDate(state.tat_due_at)}`:'TAT tracked by policy';
  const readOnlyReason=!closed&&!canAct&&!((isOrder||fixedScreen)&&canReview)&&data ? (requiresOwner&&!ownerMatches?'This case belongs to the assigned workflow owner. Resolve assignment or branch access with your allocation manager.':!isCurrent?'Complete the current step: '+data.sub_stage+'. This step is available for review only.':isSanction&&access&&!currentSanctionAllowed?'Your role does not have permission for this Sanction step.':'This action requires the configured branch role.') : '';
  if(!data)return <section className="panel post-sanction-workspace"><h2>{step}</h2>{error?<><p role="alert">{error}</p><button onClick={()=>{setError('');load();}}>Retry</button></>:'Loading workflow…'}</section>;
  return <div className={`post-sanction-workspace ${isSanction?'sanction-reference-workspace':''}`}>
    <FloatingStepStatus key={applicationId+'-'+stage+'-'+step} step={step} status={displayStepStatus} tat={displayTat} readOnlyReason={readOnlyReason}
      critical={Boolean(state.tat_breached||data.open_query_count>0)} attention={Boolean(state.tat_paused_by_query||state.tat_configuration_required)}>
      <dl className="case-info-details"><div><dt>Step status</dt><dd>{displayStepStatus}</dd></div><div><dt>TAT</dt><dd>{displayTat}</dd></div>
        {!closed&&activeRole&&<div><dt>Responsible role</dt><dd>{activeRole}</dd></div>}</dl>
      {!closed&&<div className="floating-step-guidance" role="group" aria-label="What to do next">
        <p><strong>Next:</strong> {!isCurrent&&<span>{data.stage} · {currentStep} — </span>}{nextActionText}</p>
        {!isCurrent&&onNavigateStep&&canNavigateCurrent&&<button type="button" className="secondary" onClick={()=>onNavigateStep(currentStep,data.stage)}>Go to current step</button>}
        {!isCurrent&&!canNavigateCurrent&&<small>The current step is not available to your role.</small>}
        {isCurrent&&!canAct&&!(fixedScreen&&canReview)&&<small>Only the authorized officer can complete this step.</small>}
      </div>}
    </FloatingStepStatus>
    {!closed&&isCurrent&&data.open_query_count>0&&<section className="panel entry" role="status">
      <strong>{data.open_query_count===1?'1 outstanding query':`${data.open_query_count} outstanding queries`}</strong>
      <p>Clear the case queries before advancing this step.</p>
      {onOpenQueries&&<button type="button" onClick={onOpenQueries}>Open Query</button>}
    </section>}
    {(error||notice)&&<div className={error?'error-banner':'success-banner'} role="status">{error||notice}</div>}
    {closed&&<section className="panel"><strong>Case closed</strong><p className="muted-copy">This application is read-only after payout or a terminal decision.</p></section>}


    {isSanction&&step!=='Customer Acceptance'&&<section className="panel entry"><h3>{state.sanction?'Issued sanction terms':'Final Credit-approved terms'}</h3>
      {terms?<><div className="form-grid"><label>Approved amount<input readOnly value={formatIndianAmount(terms.amount)}/></label><label>Annual interest rate (%)<input readOnly value={terms.annual_interest_rate??'—'}/></label><label>Tenure (months)<input readOnly value={terms.tenure_months??'—'}/></label>{state.sanction?.valid_until&&<label>Valid until<input readOnly value={state.sanction.valid_until}/></label>}</div><p className="muted-copy">Terms are read-only. Changes require an authorized return to Credit and fresh approval.</p></>:<p role="alert">{data.approved_credit_error||'Final Credit Approval is required before sanction.'}</p>}
    </section>}
    {((!isSanction&&!postOps)||isDecision||postOps&&step==='Pre-disbursement Clearance')&&data.conditions?.length>0&&<section className="panel"><h3>Credit conditions</h3><div className="table-scroll" tabIndex={0}><table><thead><tr><th>Condition</th><th>Type</th><th>Owner</th><th>Due stage</th><th>Status</th></tr></thead><tbody>{data.conditions.map(item=><tr key={item.id}><td>{item.description}</td><td>{item.condition_type}</td><td>{item.owner_role}</td><td>{item.due_stage}</td><td>{item.status}</td></tr>)}</tbody></table></div></section>}
    {state.fee_breakup&&(isOrder||postOps&&step==='Agreement Verification'||!isSanction&&!postOps)&&<section className="panel"><h3>Sanction fee breakup · issued terms</h3><div className="table-scroll" tabIndex={0}><table><thead><tr><th>Charge</th><th>Base</th><th>GST</th><th>Total</th></tr></thead><tbody>{(state.fee_breakup.charges||[]).map((fee,index)=><tr key={`${fee.charge_code}-${index}`}><td>{fee.name||fee.charge_code}</td><td>{formatIndianAmount(fee.base)}</td><td>{formatIndianAmount(fee.gst)}</td><td>{formatIndianAmount(fee.total)}</td></tr>)}</tbody><tfoot><tr><th>Gross {formatIndianAmount(state.fee_breakup.gross_sanctioned_amount)}</th><td colSpan="2">Net disbursal</td><th>{formatIndianAmount(state.fee_breakup.net_disbursal)}</th></tr></tfoot></table></div><p className="muted-copy">APR on net amount: {state.fee_breakup.apr_pct??'—'}% · EMI and interest use sanctioned principal.</p></section>}
    {postOps&&!readOnlySigning&&(step==='Agreement Generation'||consolidated&&step==='eNACH Mandate')&&<section className="panel entry"><h3>Accepted Sanction documents</h3>
      <p>{acceptance?'Accepted · '+(acceptance.document_language||'Language not recorded'):'Customer acceptance not recorded'}</p>
      {acceptedOriginals.map(doc=><div className="button-row" key={doc.id}><strong>{doc.title||(doc.category==='KFS'?'KFS':doc.category==='SANCTION_ORDER'?'Sanction Order':'Sanction document')}</strong><a href={docUrl(doc)}>Original PDF</a>{acceptedCopies.filter(copy=>copy.source_document_id===doc.id).map(copy=><a key={copy.id} href={docUrl(copy)}>{acceptance?.simulated?'Test-only PDF':'Signed PDF'}</a>)}</div>)}
      {acceptance&&!acceptedOriginals.length&&<p>Accepted source documents are not identified in this legacy record. Consult application history.</p>}
      {historicalDocs.length>0&&<details><summary>Earlier / alternate-language sanction PDFs ({historicalDocs.length})</summary>{historicalDocs.map(doc=><div key={doc.id}><a href={docUrl(doc)}>{doc.file_name}</a></div>)}</details>}
    </section>}

    {canAct&&isDecision&&<section className="panel entry sanction-action-card">
      <div className="sanction-action-heading"><div><h3>{pendingApproval?(singleApproval?'Sanction review':'Sanction checker review'):singleApproval?'Issue sanction':'Submit sanction decision'}</h3><p>{singleApproval?'Your role is authorized for Single Approval.':'A separate authorized checker must approve your submission.'}</p></div><span className={'sanction-mode-badge '+(singleApproval?'single':'')}>{singleApproval?'Single Approval':'Maker–Checker'}</span></div>
      {pendingApproval?<><div className="sanction-status-line"><strong>Pending approval</strong><span>Maker employee ID {pendingApproval.maker_id}</span></div>
      {isMaker(pendingApproval)&&!singleApproval?<p role="status">Submitted successfully. A different authorized Sanction checker must approve or reject this request.</p>:!canApproveSanction?<p role="status">Your role can view this pending request but does not have approval permission.</p>:<><label>Decision remarks<textarea value={remarks} maxLength={1000} onChange={event=>setRemarks(event.target.value)}/></label><div className="button-row"><GuardedAction className="accent" disabled={busy||!validRemarks||actorId==null} reason={busy?'An action is in progress.':actorId==null?'An authenticated approver is required.':'Enter decision remarks (at least two characters).'} onClick={()=>post(`sanction/${pendingApproval.id}/decision`,{decision:'APPROVE',comment:remarks.trim()})}>Approve sanction</GuardedAction>{!isMaker(pendingApproval)&&<><label>Rejection reason<select id="exit-reason-code" value={form.reason_code||''} onChange={event=>val('reason_code',event.target.value)}><option value="">Choose reason</option>{(options.sanction_reasons||[]).map(item=><option key={item.code} value={item.code}>{item.code} · {item.label||item.description}</option>)}</select></label><GuardedAction disabled={busy||!validRemarks||!form.reason_code||actorId==null} reason={busy?'An action is in progress.':actorId==null?'An authenticated approver is required.':!validRemarks?'Enter decision remarks (at least two characters).':'Choose a rejection reason.'} onClick={()=>post(`sanction/${pendingApproval.id}/decision`,{decision:'REJECT',comment:remarks.trim(),reason_code:form.reason_code})}>Reject sanction</GuardedAction></>}</div></>}</>:canSubmitSanction?<><p className="muted-copy">Review the final Credit-approved terms above. {singleApproval?(fixedProduct?'Approval locks the terms for loan document generation.':'Approval issues the Sanction Order and KFS in one action.'):'Submission sends the decision to a different authorized employee.'}</p><label>Remarks<textarea value={remarks} maxLength={1000} onChange={event=>setRemarks(event.target.value)}/></label><GuardedAction className="accent" disabled={busy||!validRemarks||!data.approved_credit_terms} reason={busy?'An action is in progress.':!data.approved_credit_terms?'Final Credit approval terms are required.':'Enter sanction remarks (at least two characters).'} onClick={()=>post('sanction',{remarks:remarks.trim(),...(singleApproval?{single_approval:true}:{})})}>{singleApproval?'Approve & issue sanction':'Submit sanction for checker'}</GuardedAction></>:<p role="status">A Sanction employee with submit permission must prepare this request.</p>}
    </section>}
    {isDecision&&state.sanction&&data.sub_stage!=='Sanction Decision'&&<section className="panel sanction-review-summary"><h3>Sanction issued</h3><p>Approved by employee {state.sanction.approved_by} · {formatDate(state.sanction.approved_at)}</p><button className="accent" onClick={()=>onNavigateStep?.('Sanction Order + KFS')}>{fixedProduct?'Open document signing':'Review Sanction Order + KFS'}</button></section>}
    {readOnlySigning&&<section className="panel entry sanction-document-review fixed-sanction">
      <div className="section-title"><div><h3>Loan documents & signing</h3><small>{acceptance?'Customer acceptance recorded · Read-only':'Read-only loan document records'}</small></div><div className="signing-header-actions"><SigningStatus status={acceptance?.simulated?{tone:'neutral',label:'Test only'}:acceptance?{tone:'complete',label:'Completed'}:{tone:issuedDocs.length?'progress':'pending',label:issuedDocs.length?'In progress':'Pending'}}/><ReadOnlySigningDocuments rows={signingRows} acceptance={acceptance} urlFor={docUrl} historicalDocs={historicalDocs}/></div></div>
      {acceptance&&!acceptedOriginals.length&&<p className="muted-copy">Accepted source documents are not identified in this legacy record. Consult application history.</p>}
    </section>}
    {fixedScreen&&<section className="panel entry sanction-document-review fixed-sanction">
      <div className="section-title"><div><h3>Loan documents & signing</h3><small>All required signed PDFs move the application to Post-Ops.</small></div><div className="signing-header-actions"><SigningStatus status={needsRegeneration?{tone:"pending",label:"Outdated"}:consolidated?{tone:"progress",label:"In progress"}:{tone:"pending",label:"Pending"}}/><SigningDocumentsPopup>
      {error&&<p role="alert" className="error-banner">Document action: {error}</p>}
      <div className="table-scroll case-document-list signing-document-list" tabIndex={0}><table className="fixed-sanction-table"><thead><tr><th>Document</th><th>Print / Download</th><th>Upload signed PDF</th><th>View</th><th>Status</th></tr></thead>
        <tbody>{fixedRows.map(row=>{
          const doc=consolidated?issuedDocs.find(item=>item.slot===row.slot):null;
          const signed=doc&&manualCopies[doc.id];
          const reason=!doc?'Generate the applicable documents first.':!fixedCanUpload?(acceptanceBaseReason||'Authorized Sanction officer required.'):manualUploadReason(doc);
          return <tr key={row.slot}><td><span className="supporting-document-name"><FileText size={15} aria-hidden="true"/><strong>{row.label}</strong></span><small>{row.description}</small>{doc?.page_count>0&&<small>{doc.page_count} {doc.page_count===1?'page':'pages'}</small>}</td>
            <td>{doc?<a href={docUrl(doc)} download={doc.file_name}>Download PDF</a>:<small>Not generated</small>}</td>
            <td>{doc&&canReview&&!sanctionExpired&&!needsRegeneration&&reviewed?<div className="fixed-upload">
              {doc.signer_roles?.length>0&&<small>Signers: {doc.signers?.map(person=>person.name+' ('+person.role+')').join(', ')||doc.signer_roles.join(', ')}</small>}
              {doc.estamp&&<label>Verified physical stamp reference<input value={form['stamp_ref_'+doc.id]||''} maxLength={160} onChange={e=>val('stamp_ref_'+doc.id,e.target.value)}/><small>Approved duty ₹{doc.stamp_rule?.amount}</small></label>}
              <label className="check-row"><input type="checkbox" disabled={!fixedCanUpload||busy} checked={checks['attest_upload_'+doc.id]===doc.sha256} onChange={e=>check('attest_upload_'+doc.id,e.target.checked?doc.sha256:false)}/>I have compared the signed PDF with this original and verified every required signature and applicable stamp.</label>
              <label>Upload signed PDF<input type="file" accept="application/pdf,.pdf" aria-label={'Upload signed '+row.label+' PDF'} disabled={!!reason} aria-describedby={reason?acceptanceReasonId+'-fixed-'+doc.id:undefined} onChange={e=>uploadSignedFile(doc,e)}/></label>{reason&&<small id={acceptanceReasonId+'-fixed-'+doc.id}>{reason}</small>}
            </div>:<small>{doc?reason:row.slot==='insurance'&&consolidated?'Not applicable':'Generate first'}</small>}</td>
            <td><SigningPreview label={row.label} original={doc} signed={signed} urlFor={docUrl}/></td>
            <td><SigningStatus status={signingStatus({original:doc,signed,outdated:needsRegeneration,reviewed,notApplicable:!doc&&row.slot==='insurance'&&consolidated})}/></td></tr>;
        })}</tbody></table></div>
      {consolidated&&!reviewed&&canReview&&!sanctionExpired&&!needsRegeneration&&issuedDocs.length>0&&<label className="check-row fixed-original-review"><input type="checkbox" disabled={busy} checked={false} onChange={e=>{if(e.target.checked)post('sanction/documents/review',{documents:Object.fromEntries(issuedDocs.map(doc=>[String(doc.id),doc.sha256])),remarks:'Officer reviewed all issued originals and approved terms'});}}/>I reviewed every generated original PDF and confirmed the approved terms. Enable signed PDF uploads.</label>}
</SigningDocumentsPopup>
</div></div>
      {canReview&&!sanctionExpired?<div className="fixed-sanction-toolbar">
        <label>Signing method<select aria-label="Signing method" value="SIGNED_COPY" onChange={()=>{}}><option value="SIGNED_COPY">Manual</option><option value="ESIGN" disabled>eSign – provider support pending</option></select><small>Consolidated eSign is not yet enabled.</small></label>
        <div className="fixed-sanction-actions"><GuardedAction className="accent" disabled={busy||!fixedIssueReady} reason={busyReason||fixedBlocker} onClick={generateSanctionOrder}>Generate Sanction Order</GuardedAction><GuardedAction type="button" disabled={busy} reason={busyReason} onClick={()=>setReadinessRevision(value=>value+1)}>Refresh readiness</GuardedAction></div>
      </div>:<p>{sanctionExpired?'Sanction expired. Re-approval is required.':'Only the authorized Sanction officer can issue or sign these documents.'}</p>}
      {needsRegeneration&&<p role="alert">Case data changed. Generate Sanction Order again before signing. Previous documents are retained.</p>}
      {!consolidated&&issuedDocs.length>0&&<details><summary>Previously issued PDFs ({issuedDocs.length})</summary>{issuedDocs.map(doc=><p key={doc.id}><a href={docUrl(doc)}>{doc.title||doc.file_name}</a></p>)}</details>}
      {(state.sanction.document_issue_history||[]).length>0&&<details><summary>Previous document issues ({state.sanction.document_issue_history.length})</summary>{state.sanction.document_issue_history.map((issue,index)=><div key={index}><small>{issue.reason||'Superseded issue'}</small>{(issue.documents||[]).map(doc=><p key={doc.id}>{doc.title||doc.file_name} · <a href={docUrl(doc)} target="_blank" rel="noopener noreferrer">Original PDF</a>{issue.manual_signed_documents?.[doc.id]&&<> · <a href={docUrl(issue.manual_signed_documents[doc.id])} target="_blank" rel="noopener noreferrer">Signed PDF</a></>}</p>)}</div>)}</details>}
      {consolidated&&reviewed&&canReview&&!sanctionExpired&&executionDocs.length>0&&executionDocs.every(doc=>manualCopies[doc.id])&&<><p>All signed copies are saved. If acceptance was blocked, confirm the saved evidence and retry without uploading again.</p><label className="check-row"><input type="checkbox" checked={!!form.retry_confirm} onChange={e=>val('retry_confirm',e.target.checked)}/>I verified every saved signed PDF and required signature and stamp.</label><GuardedAction className="accent" disabled={busy||!form.retry_confirm} reason={busyReason||'Confirm all saved signed evidence.'} onClick={()=>post('acceptance',{mode:'SIGNED_COPY',accepted_at:new Date().toISOString(),document_language:executionLanguage,confirm_manual:true,verified_signed_documents:Object.fromEntries(executionDocs.map(doc=>[String(manualCopies[doc.id].id),manualCopies[doc.id].sha256])),confirmed_manual_signers:requiredSigners.map(s=>s.key)})}>Retry acceptance</GuardedAction></>}
      {sanctionExpired&&canReview&&<><label>Reason<textarea value={remarks} onChange={e=>setRemarks(e.target.value)}/></label><GuardedAction disabled={busy||!validRemarks} reason={busyReason||'Enter re-approval remarks.'} onClick={()=>post('sanction/reapproval',{remarks})}>Send for re-approval</GuardedAction></>}
    </section>}
    {fixedProduct&&isSanction&&step==='Customer Acceptance'&&!fixedScreen&&!acceptance&&state.sanction&&(liveExecution||Object.keys(manualCopies).length>0)&&<section className="panel"><strong>Existing signing in progress</strong><p>Previously issued originals and signing evidence remain linked to this case. Complete the existing signing process{!liveExecution?' or explicitly re-issue loan documents from the document tab.':'. Reconcile the existing vendor request before changing the issue.'}</p>{!liveExecution&&<button type="button" onClick={()=>onNavigateStep?.('Sanction Order + KFS')}>Open document tab</button>}</section>}
    {isOrder&&!fixedScreen&&!readOnlySigning&&<section className="panel sanction-document-review">
      <div className="section-title"><div><h3>{fixedProduct?"Loan documents":configured||!issuedDocs.length?"Configured Sanction documents":"Issued Sanction Order and KFS"}</h3><p className="muted-copy">Open each PDF, compare with the issued terms, then confirm review.</p></div><span className={'sanction-mode-badge '+(reviewed?'single':'')}>{reviewed?'Verified by staff':'Review required'}</span></div>
      {!state.sanction?<p>Complete Sanction Decision first. Issue the approved document templates after approval.</p>:<>
      {canReview&&!liveExecution&&!state.sanction.customer_acceptance&&<div className="button-row"><label>Issue language<select value={form.issue_language||state.sanction.document_language||'English'} onChange={e=>val('issue_language',e.target.value)}><option>English</option><option>Telugu</option></select></label>{issuedDocs.length>0&&<label>Re-issue reason<textarea value={form.reissue_reason||''} maxLength={1000} onChange={e=>val('reissue_reason',e.target.value)} /></label>}{!consolidated&&!(data.product_code==='PERSONAL_EMPLOYEE'&&!issuedDocs.length)&&<GuardedAction className="accent" reason={issueReason} disabled={busy||sanctionExpired||(Object.keys(manualCopies).length>0&&(form.reissue_reason||'').trim().length<2)} onClick={async()=>{const result=await post('sanction/documents/generate',{document_language:form.issue_language||state.sanction.document_language||'English',...((form.reissue_reason||'').trim()?{reissue_reason:form.reissue_reason.trim()}:{})});if(result){setChecks({});setPreview(null);}}}>{issuedDocs.length?'Re-issue approved documents':'Generate Sanction Order'}</GuardedAction>}</div>}
      {canReview&&Object.keys(manualCopies).length>0&&!liveExecution&&<p role="alert">Re-issuing preserves the old PDFs and signed uploads in history, but requires review, physical signing and upload of both new PDFs.</p>}
      {canReview&&!configured&&issuedDocs.length>0&&!liveExecution&&!state.sanction.customer_acceptance&&!sanctionExpired&&<details className="entry">
        <summary>Upload externally approved original PDFs (manual signing)</summary>
        <p>Use this only if your company has already issued the application-specific Sanction Order and KFS outside LOS. Upload the two unsigned PDFs with the current approved terms, APR, fees and schedule. These are not template-master approvals. A new issue replaces the active review and requires fresh signed copies; the previous files remain in history.</p>
        <label>External Sanction Order PDF<input type="file" accept="application/pdf,.pdf" onChange={e=>val('external_order',e.target.files?.[0])}/></label>
        <label>External KFS PDF<input type="file" accept="application/pdf,.pdf" onChange={e=>val('external_kfs',e.target.files?.[0])}/></label>
        <label>Company approval reference<input value={form.external_reference||''} maxLength={500} onChange={e=>val('external_reference',e.target.value)}/></label>
        <label>Import reason<textarea value={form.external_reason||''} maxLength={1000} onChange={e=>val('external_reason',e.target.value)}/></label>
        <label className="check-row"><input type="checkbox" checked={!!form.external_confirm} onChange={e=>val('external_confirm',e.target.checked)}/>I confirm these are the company-approved unsigned documents for this application and the issued sanction terms and KFS fees match.</label>
        <GuardedAction className="accent" reason={importReason} disabled={busy||!form.external_order||!form.external_kfs||!form.external_confirm||(form.external_reference||'').trim().length<2||(form.external_reason||'').trim().length<2} onClick={async()=>{
          const upload=new FormData();upload.append('sanction_order',form.external_order);upload.append('kfs',form.external_kfs);
          upload.append('document_language',form.issue_language||state.sanction.document_language||'English');
          upload.append('approval_reference',form.external_reference.trim());upload.append('reason',form.external_reason.trim());upload.append('confirm_approved','true');
          if(await post('sanction/documents/import-originals',upload)){setChecks({});setPreview(null);setForm({});}
        }}>Import original PDF pair</GuardedAction>
      </details>}
      {canReview&&!state.sanction?.customer_acceptance&&<section className="entry">
        <h3>Consolidated agreement and insurance readiness</h3>
        <p>Check the fixed agreement sections and insurance choice against approved content, then render review copies. Review copies are not issued originals and cannot be used for customer acceptance. Generate final originals only after the readiness check passes.</p>
        <label className="check-row"><input type="checkbox" checked={!!form.separate_kfs} onChange={e=>{val('separate_kfs',e.target.checked);setPackReadiness(null);}}/>Show KFS as a separate PDF</label>
        <GuardedAction type="button" disabled={busy} reason={busyReason} onClick={checkPackReadiness}>Check consolidated pack</GuardedAction>
        {packReadiness&&<div role="status"><p>{packReadiness.message}</p>{packReadiness.execution_blockers?.length>0&&<div><strong>Before signing</strong><ul>{packReadiness.execution_blockers.map(message=><li key={message}>{message}</li>)}</ul></div>}{(packReadiness.slots||[]).map(slot=><div key={slot.name}><strong>{slot.name==='kfs'?'KFS':slot.name==='insurance'?'Insurance':'Agreement pack'}</strong><ul>{slot.sections.map((item,index)=><li key={item.template_id+':'+index}>{item.name}</li>)}</ul>{slot.signers?.length>0&&<><strong>Required signers</strong><ul>{slot.signers.map(person=><li key={person.key}>{person.role}: {person.name}</li>)}</ul></>}{slot.stamp_rule&&<p>{slot.stamp_rule.required?'Approved stamp duty: ₹'+slot.stamp_rule.amount:'Approved stamp duty: not required'} ({slot.stamp_rule.state_code})</p>}{packReadiness.ready&&<GuardedAction type="button" disabled={busy||sanctionExpired} reason={busyReason||expiryReason} onClick={()=>renderPackPreview(slot.name)}>Render {slot.name==='kfs'?'KFS':slot.name==='insurance'?'insurance':'agreement'} review PDF</GuardedAction>}</div>)}</div>}
        {packReadiness?.ready&&<><GuardedAction className="accent" type="button" reason={consolidatedIssueReason} disabled={busy||sanctionExpired||!!liveExecution||!packReadiness.execution_enabled||(issuedDocs.length>0&&!consolidated&&(form.reissue_reason||'').trim().length<2)||(consolidated&&Object.keys(manualCopies).length>0&&(form.reissue_reason||'').trim().length<2)} onClick={async()=>{const result=await post('sanction/documents/consolidated-issue',{document_language:packLanguage,separate_kfs:!!form.separate_kfs,...((form.reissue_reason||'').trim()?{reissue_reason:form.reissue_reason.trim()}:{})});if(result){setPackReadiness(null);setPackPreview(null);setChecks({});setForm({});}}}>{issuedDocs.length?'Issue or re-issue consolidated originals':'Generate final documents'}</GuardedAction>{reissueRequired&&<small>Existing document history is retained when originals are replaced.</small>}</>}
        {sanctionExpired&&<small>Sanction expired. Obtain re-approval before previewing.</small>}
        {packPreview&&<CaseOverlayDialog title={`Review copy only · ${packPreview.pages} pages`} closeLabel="Close review PDF" onClose={()=>setPackPreview(null)} className="case-document-preview-dialog"><div className="sanction-pdf-preview"><p>Not issued for signing. The workflow remains unchanged.</p><iframe title="Consolidated review PDF" src={packPreview.url}/><a href={packPreview.url} download={packPreview.name}>Download review PDF</a><details><summary>PDF integrity hash</summary><code style={{overflowWrap:'anywhere'}}>{packPreview.hash}</code></details></div></CaseOverlayDialog>}
      </section>}
      {!issuedDocs.length&&<p role="alert">No approved documents issued yet. Approve the product document configuration in Masters and generate the Sanction documents.</p>}
      <div className="sanction-document-grid">{displayedIssuedDocs.map(doc=><article key={doc.id} className="sanction-document-card">
        <div><strong>{doc.title||(doc.category==='KFS'?'Key Facts Statement (KFS)':'Sanction Order')}</strong><small>{(doc.template_code||doc.file_name||'').match(/(?:_|-)TE(?:\.pdf)?$/i)?'Telugu':'English'} · Version {doc.version||'—'}</small></div>
        <div className="button-row"><button type="button" onClick={()=>setPreview(doc)}>Preview PDF</button><a href={docUrl(doc)} download={doc.file_name} target="_blank" rel="noopener noreferrer">Download</a></div>
        <small className="sanction-document-filename">{doc.file_name}</small>
        {configured&&<small>{doc.signing_method==='NONE'?'No signature required':doc.signing_method+' · '+(doc.signer_roles||[]).join(', ')} · {doc.estamp?'eStamp required':'No eStamp'}</small>}
        {canReview&&!liveExecution&&!state.sanction.customer_acceptance&&!sanctionExpired&&<><button type="button" onClick={()=>{setRestoreId(restoreId===doc.id?null:doc.id);val('restore_file',null);val('restore_reason','');}}>Restore original from backup</button>
          {restoreId===doc.id&&<div className="entry"><p>Choose the exact original PDF previously downloaded or backed up. A signed or changed PDF cannot restore the original.</p>
            <label>Original backup PDF<input type="file" accept="application/pdf,.pdf" onChange={e=>val('restore_file',e.target.files?.[0])}/></label>
            <label>Restoration reason<input value={form.restore_reason||''} maxLength={1000} onChange={e=>val('restore_reason',e.target.value)}/></label>
            <GuardedAction className="accent" reason={restoreReason} disabled={busy||!form.restore_file||(form.restore_reason||'').trim().length<2} onClick={async()=>{
              const upload=new FormData();upload.append('file',form.restore_file);upload.append('reason',form.restore_reason.trim());
              if(await post('sanction/documents/'+doc.id+'/restore-original',upload)){setRestoreId(null);setChecks({});}
            }}>Restore identical original</GuardedAction></div>}</>}

        {canReview&&!reviewed&&<label className="check-row"><input type="checkbox" checked={!!checks['doc_'+doc.id]} onChange={event=>check('doc_'+doc.id,event.target.checked)}/>Reviewed PDF and terms</label>}
      </article>)}</div>
      {historicalDocs.length>0&&<details><summary>Earlier / alternate-language sanction PDFs ({historicalDocs.length})</summary>{historicalDocs.map(doc=><div key={doc.id}><a href={docUrl(doc)}>{doc.file_name}</a></div>)}</details>}
      {preview&&<CaseOverlayDialog title={preview.file_name} closeLabel="Close preview" onClose={()=>setPreview(null)} className="case-document-preview-dialog"><div className="sanction-pdf-preview"><iframe title={'Preview '+preview.file_name} src={docUrl(preview)}/><a href={docUrl(preview)} target="_blank" rel="noopener noreferrer">Open PDF in new tab</a></div></CaseOverlayDialog>}
      {reviewed?<p role="status">Verified by employee {state.sanction.document_review?.reviewed_by} · {formatDate(state.sanction.document_review?.reviewed_at)}</p>:canReview?<div className="entry"><label>Verification remarks<textarea value={remarks} maxLength={1000} onChange={event=>setRemarks(event.target.value)}/></label><GuardedAction className="accent" disabled={busy||!reviewComplete||!validRemarks} reason={busy?'An action is in progress.':!reviewComplete?'Review and confirm all required issued documents.':'Enter verification remarks (at least two characters).'} onClick={()=>post('sanction/documents/review',{documents:Object.fromEntries(issuedDocs.map(doc=>[String(doc.id),doc.sha256])),remarks:remarks.trim()})}>{configured?"Verify configured documents":"Verify Sanction Order & KFS"}</GuardedAction></div>:<p className="muted-copy">Document verification requires Sanction acceptance permission for this application’s branch.</p>}
      {data.stage==='Sanction'&&data.sub_stage==='Customer Acceptance'&&<GuardedAction className="accent" disabled={!reviewed||!canReview} reason={!reviewed?'Complete document verification first.':'The authorized reviewer is required.'} onClick={()=>onNavigateStep?.('Customer Acceptance')}>Open Customer Acceptance</GuardedAction>}
      </>}
    </section>}
    {isSanction&&step==='Customer Acceptance'&&!fixedScreen&&!reviewed&&!state.sanction?.customer_acceptance&&<section className="panel"><h3>Document verification pending</h3><p>Verify the issued Sanction Order and KFS before recording acceptance.</p><button className="accent" onClick={()=>onNavigateStep?.('Sanction Order + KFS')}>Review Sanction Order + KFS</button></section>}
    {isSanction&&step==='Customer Acceptance'&&!readOnlySigning&&executedDocs.length>0&&<section className="panel"><div className="section-title"><h3>Executed Sanction Order &amp; KFS</h3><span className="status-pill">MOCK · Test only</span></div><p className="muted-copy">These files are simulations, not valid legal signatures or stamp certificates. Original reviewed PDFs remain unchanged.</p><div className="sanction-document-grid">{executedDocs.map(doc=><article key={doc.id} className="sanction-document-card"><strong>{doc.category.startsWith('KFS')?'Key Facts Statement (KFS)':'Sanction Order'}</strong><small>{doc.stamp_reference?'Mock stamped and signed':'Mock signed'}</small><a href={docUrl(doc)} target="_blank" rel="noopener noreferrer">Download test PDF</a></article>)}</div></section>}
    {isSanction&&step==='Customer Acceptance'&&!readOnlySigning&&state.sanction?.customer_acceptance&&<section className="panel"><h3>Customer acceptance recorded</h3><p>{state.sanction.customer_acceptance.mode} · {formatDate(state.sanction.customer_acceptance.accepted_at)}</p></section>}
    {canAct&&canAcceptSanction&&stage==='Sanction'&&step==='Customer Acceptance'&&!fixedScreen&&!state.sanction?.customer_acceptance&&<section className="panel entry"><h3>Record customer acceptance</h3>{sanctionExpired&&<div><p className="muted-copy">Sanction expired on {formatDate(state.sanction.valid_until)}. Re-approval is required.</p><label>Reason<textarea value={remarks} onChange={event=>setRemarks(event.target.value)}/></label><GuardedAction disabled={busy||!remarks} reason={busy?'An action is in progress.':'Enter the required remarks.'} onClick={()=>post('sanction/reapproval',{remarks})}>Send expired sanction for re-approval</GuardedAction></div>}<div className="form-grid"><label>Acceptance mode<select disabled={!!liveExecution||externalOriginals||consolidated} title={liveExecution?'Vendor signing already started':externalOriginals||consolidated?'These originals require manual signing; consolidated eSign is not yet supported':''} value={executionMode} onChange={event=>val('mode',event.target.value)}>{!externalOriginals&&!consolidated&&<option value="ESIGN" disabled={!digitalAllowed}>eSign</option>}<option value="SIGNED_COPY" disabled={!manualAllowed}>Manual signed documents</option></select></label><label>Accepted date/time<input type="datetime-local" value={form.accepted_at||new Date().toISOString().slice(0,16)} onChange={event=>val('accepted_at',event.target.value)}/></label><label>Customer reference<input value={form.customer_reference||''} onChange={event=>val('customer_reference',event.target.value)}/></label></div>{executionMode==='ESIGN'&&<div className="sanction-execution">
      <div className="section-title"><div><h3>{configured?"Sign configured documents":"Execute Sanction Order & KFS"}</h3><p className="muted-copy">Only the reviewed PDFs in the selected language will be used.</p></div><span className="status-pill">{executionConfig?.environment||'Unavailable'} · {executionConfig?.mode||'Disabled'}</span></div>
      <label>Customer document language<select disabled={!!liveExecution||mapped} value={executionLanguage} onChange={event=>val('document_language',event.target.value)}><option>English</option><option>Telugu</option></select></label>
      <div className="sanction-document-grid">{executionDocs.map(doc=><article key={doc.id} className="sanction-document-card"><strong>{doc.title||(doc.category==='KFS'?'Key Facts Statement (KFS)':'Sanction Order')}</strong><small>{(doc.estamp??doc.category==='KFS')?'E-stamp first, then e-sign':'E-sign'}</small><a href={docUrl(doc)} target="_blank" rel="noopener noreferrer">View reviewed PDF</a></article>)}</div>
      <p role="status" className={executionConfig?.ready||executionConfig?.start_ready?'muted-copy':'error-banner'}>{executionConfig?.message||'Signing configuration unavailable. Refresh the case.'}</p>
      {configurationChecks.length>0&&<div className="signdesk-config-checks">
        <div className="section-title"><strong>UAT configuration checks</strong><GuardedAction type="button" disabled={busy} reason={busyReason} onClick={()=>{setError('');load();}}>Refresh configuration</GuardedAction></div>
        <ul aria-label="SignDesk configuration checks">{configurationChecks.map(item=><li key={item.name}><div><code>{item.name}</code><span className={'status-pill '+(item.status==='CONFIGURED'?'':'signdesk-config-blocker')}>{item.status}</span></div>{item.status!=='CONFIGURED'&&<small>{item.detail}</small>}</li>)}</ul>
        <small>Credential status confirms presence only. Vendor authentication and signed PDF retrieval are not verified here.</small>
      </div>}
      {(executionConfig?.start_ready||(executionConfig?.environment==='UAT'&&executionConfig?.mode!=='MOCK')||liveExecution)&&<div className="entry">
        {requiresStamp&&<><label>Execution state (two-letter stamp code){Array.isArray(configuredStates)&&!liveExecution?<select value={executionState} disabled={!executionConfig?.start_ready} aria-describedby={stateReason?acceptanceReasonId+'-state':undefined} onChange={event=>val('execution_state',event.target.value)}><option value="">Select approved state</option>{configuredStates.map(code=><option key={code} value={code}>{code}</option>)}</select>:<input maxLength={2} value={executionState} disabled={!!liveExecution||!executionConfig?.start_ready} aria-describedby={stateReason?acceptanceReasonId+'-state':undefined} onChange={event=>val('execution_state',event.target.value.toUpperCase())}/>}</label>{stateReason&&<small id={acceptanceReasonId+'-state'} className="form-disabled-reason">{stateReason}</small>}
        <small className="muted-copy">The selected state must also have a currently approved KFS stamp duty rule. Verify the actual PDF signature placement with the provider.</small></>}
        <label className="check-row"><input type="checkbox" checked={!!form.confirm_uat} onChange={event=>val('confirm_uat',event.target.checked)}/>{requiresStamp?'I confirm the execution state, approved stamp duty and use of test customer data in SignDesk UAT.':'I confirm use of test customer data in SignDesk UAT.'}</label>
        {liveExecution&&<div role="status"><strong>{liveExecution.status.replaceAll('_',' ')}</strong><p>Reference: {liveExecution.reference}</p>{liveExecution.stamp_reference&&<p>Stamp reference: {liveExecution.stamp_reference}</p>}{liveExecution.sign_reference&&<p>Sign reference: {liveExecution.sign_reference}</p>}{liveExecution.docket_id&&<p>Docket: {liveExecution.docket_id}</p>}{liveExecution.stamped_sha256&&<a href={`/api${API}/cases/${applicationId}/sanction/signdesk/stamped-kfs`} target="_blank" rel="noopener noreferrer">Download UAT stamped KFS</a>}<p>{liveExecution.status.includes("RECONCILE")||liveExecution.status.endsWith("SUBMITTING")?"Check this reference in the SignDesk dashboard. Do not submit a duplicate request.":liveExecution.status==="STAMP_PENDING"?"Stamp processing is pending. Refresh the same request after the provider has processed it.":"Waiting for all signed PDFs; customer acceptance remains blocked."}</p></div>}
        <GuardedAction className="accent" reason={uatStartReason} disabled={busy||!digitalAllowed||!executionConfig?.start_ready||sanctionExpired||!reviewed||(!manualPairReady||Object.keys(manualCopies).length>0)||!form.confirm_uat||!executionStateReady||Boolean(liveExecution&&liveExecution.status!=='STAMP_PENDING')} onClick={()=>post('sanction/signdesk/start',{document_language:executionLanguage,execution_state:requiresStamp?executionState:null,confirm_uat:true})}>{liveExecution?.status==='STAMP_PENDING'?'Refresh stamp request':(!requiresStamp?'Start UAT e-Sign':'Start UAT e-Stamp and e-Sign')}</GuardedAction>
      </div>}
      {liveExecution?.status==='SIGNING_PENDING'&&<div className="entry"><div className="section-title"><h3>Signing links · share manually</h3><GuardedAction type="button" disabled={busy} reason={busyReason} onClick={refreshInvitations}>Reload saved signing links</GuardedAction></div><p className="muted-copy">Copy the link for each signer and send it privately. Signing completion is not verified here.</p>
        {!invitations&&<p>Loading saved signing links…</p>}
        {invitations?.signers?.map(signer=>{
          const source=executionDocs.find(doc=>signer.reference_doc_id==='DOC-'+doc.id||signer.reference_doc_id===doc.category);
          const role=signer.signer_ref_id.endsWith('-CO_BORROWER')?'Co-applicant':signer.signer_ref_id.endsWith('-GUARANTOR')?'Guarantor':signer.signer_ref_id.endsWith('-COMPANY')?'Company':signer.signer_ref_id.endsWith('-BORROWER')?'Applicant':signer.signer_ref_id;
          return <article className="sanction-document-card" key={signer.signer_id}><strong>{role} · {source?.title||signer.reference_doc_id}</strong><small>Pending verification</small>{signer.invitation_link?<><input aria-label={role+' signing link '+signer.reference_doc_id} readOnly value={signer.invitation_link} onFocus={e=>e.target.select()}/><button type="button" onClick={async e=>{try{await navigator.clipboard.writeText(signer.invitation_link);setNotice('Invitation copied. Share only with the intended signer.');}catch{setError('Clipboard unavailable. Select and copy the link from the field.');}}}>Copy signer link</button></>:<p role="status">No link returned by SignDesk. Ask the vendor to enable invitation links in the create response.</p>}</article>;
        })}{invitations&&<small>{invitations.message}</small>}
      </div>}
      {executionConfig?.ready&&<label className="check-row"><input type="checkbox" checked={!!form.confirm_mock} onChange={event=>val('confirm_mock',event.target.checked)}/>I understand this is a test simulation, not a legally executed document.</label>}
    </div>}
    {manualPanel}
    {configured&&!manualAllowed&&<small>Manual signing unavailable: at least one document requires digital signing.</small>}{configured&&executionMode==='ESIGN'&&!digitalAllowed&&<p role="alert">The approved document policy includes manual-only documents. A single digital execution cannot complete this issue.</p>}
    {configured&&executionMode==='ESIGN'&&executionConfig?.ready&&requiredSigners.map(s=><label className="check-row" key={s.key}><input type="checkbox" checked={!!checks['mock_'+s.key]} onChange={e=>check('mock_'+s.key,e.target.checked)}/>Simulate test signature: {s.title} · {s.role.replaceAll('_',' ')}</label>)}
    {configured&&liveExecution?.requests?.length>0&&<ul>{liveExecution.requests.map(r=><li key={r.reference}>Document {r.source_document_id}: {r.status.replaceAll('_',' ')} · {r.reference}</li>)}</ul>}
    {!reviewed&&<p role="status">Review issued documents before signing.</p>}
    <GuardedAction className="accent" reason={finalAcceptanceReason} disabled={busy||sanctionExpired||!reviewed||!!liveExecution||(executionMode==='SIGNED_COPY'&&!manualReady)||(executionMode==='ESIGN'&&(!digitalAllowed||!mockSignersReady||!executionConfig?.ready||!form.confirm_mock||!manualPairReady||Object.keys(manualCopies).length>0))} onClick={()=>submit('acceptance',{mode:executionMode,accepted_at:new Date(form.accepted_at||new Date()).toISOString(),customer_reference:form.customer_reference||null,document_language:executionLanguage,confirm_manual:executionMode==='SIGNED_COPY'&&manualReady,verified_signed_documents:executionMode==='SIGNED_COPY'?Object.fromEntries(executionDocs.filter(doc=>manualCopies[doc.id]).map(doc=>[String(manualCopies[doc.id].id),checks['signed_'+doc.id]])):{},confirmed_mock_signers:configured?requiredSigners.filter(s=>checks['mock_'+s.key]).map(s=>s.key):[],confirmed_manual_signers:configured?requiredSigners.filter(s=>checks['manual_'+s.key]===manualCopies[s.docId]?.sha256&&manualCopies[s.docId]).map(s=>s.key):[],confirm_mock:executionMode==='ESIGN'&&!!form.confirm_mock})}>{executionMode==='ESIGN'&&executionConfig?.ready?(configured?'Complete test signatures and move to Post-Ops':'Simulate e-stamp and e-sign for both PDFs') :executionMode==='SIGNED_COPY'?'Verify signed documents & move to Post-Ops':'Record acceptance and lock KFS fees'}</GuardedAction></section>}
    {canAct&&!canAcceptSanction&&stage==='Sanction'&&step==='Customer Acceptance'&&<section className="panel">Customer acceptance permission is required.</section>}
    {postOps&&step==='Agreement Generation'&&consolidated&&<section className="panel entry"><h3>Agreement pack completed in Sanction</h3><p>Use the accepted original and signed PDFs above. No second agreement is generated.</p></section>}{postOps&&step==='Agreement Generation'&&!consolidated&&<section className="panel entry"><h3>Agreement and repayment annexure</h3><p>Only approved templates assigned to Post-Ops for this product and accepted customer language are generated.</p>
      {configuredAgreement.length?<ul>{configuredAgreement.map(doc=><li key={doc.id}><a href={docUrl(doc)}>{doc.title} · Download PDF</a></li>)}</ul>:agreement.document?<><a href={docUrl(agreement.document)}>Download generated agreement PDF</a><ul>{(agreement.document.templates||[]).map(doc=><li key={doc.id}>{doc.title} · {doc.doc_code}</li>)}</ul></>:<p>No agreement generated yet.</p>}
      {canAct&&<><div role="status">{!agreementReadiness?'Checking document readiness…':agreementReadiness.ready?<><strong>Ready · {agreementReadiness.language}</strong><ul>{(agreementReadiness.templates||[]).map(row=><li key={row.id}>{row.title} · v{row.version}</li>)}</ul></>:<p role="alert" id={acceptanceReasonId+'-agreement-readiness'}>{agreementReadiness.message||'Document readiness could not be confirmed.'}</p>}</div><div className="button-row"><GuardedAction className="secondary" disabled={busy||agreementReadiness===null} reason={busyReason||'Wait for the current readiness check to finish.'} onClick={refreshAgreementReadiness}>Refresh readiness</GuardedAction><GuardedAction className="accent" disabled={busy||agreementReadiness?.ready!==true} aria-describedby={agreementReadiness&&!agreementReadiness.ready?acceptanceReasonId+'-agreement-readiness':undefined} reason={busyReason||(agreementReadiness===null?'Wait for the current readiness check to finish.':'Check agreement readiness and resolve the outstanding requirements.')} onClick={()=>post('agreement/generate')}>Generate agreement PDF</GuardedAction></div></>}
    </section>}
    {postOps&&step==='Agreement Verification'&&<section className="panel entry agreement-verification-panel"><h3>Agreement verification checklist</h3>{configuredAgreement.length?<ul>{configuredAgreement.map(doc=><li key={doc.id}><a href={docUrl(doc)}>Review {doc.title}</a></li>)}</ul>:agreement.document&&<a href={docUrl(agreement.document)}>Review generated agreement PDF</a>}{agreement.verified_at&&<p>Verified by employee {agreement.verified_by} · {formatDate(agreement.verified_at)}</p>}{agreementChecks.map(([code,label])=><label className="check-row" key={code}><input type="checkbox" checked={canAct?!!checks[code]:!!agreement.checks?.[code]} disabled={!canAct||busy} onChange={event=>check(code,event.target.checked)}/>{label}</label>)}{canAct?<><label>Remarks<textarea value={remarks} onChange={event=>setRemarks(event.target.value)}/></label><GuardedAction className="accent" disabled={busy||agreementChecks.some(([code])=>!checks[code])} reason={busy?'An action is in progress.':'Confirm every required agreement check.'} onClick={()=>submit('agreement/verify',{checks,remarks})}>Verify agreement</GuardedAction></>:agreement.remarks&&<p>{agreement.remarks}</p>}</section>}
    {postOps&&step==='eSign'&&!canAct&&!configuredAgreement.length&&<section className="panel entry"><h3>Agreement signing</h3><p>{state.esign?.status||'Signing not completed'}{state.esign?.mode?' · '+state.esign.mode:''}</p>{agreement.document&&<a href={docUrl(agreement.document)}>View agreement PDF</a>}{agreement.signed_document&&<a href={docUrl(agreement.signed_document)}>{state.esign?.mode==='MOCK'?'Download test-only signed PDF':'Download verified signed agreement'}</a>}</section>}
    {postOps&&step==='eNACH Mandate'&&!canAct&&<section className="panel entry"><h3>eNACH mandate</h3><p>{state.enach?.status||'Mandate not registered'}</p>{state.enach?.reference&&<p>Reference: {state.enach.reference}</p>}{state.fallback_payment&&<p>Fallback: {state.fallback_payment.mode}</p>}<p>Current integration is test-only MOCK.</p></section>}
    {postOps&&step==='Pre-disbursement Clearance'&&<section className="panel entry"><h3>Clearance readiness</h3><ul><li>Agreement signature: {state.esign?.status||'Pending'}</li><li>eNACH / fallback: {state.fallback_payment?.mode||state.enach?.status||'Pending'}</li><li>Open pre-disbursal conditions: {openPreDisbursalConditions.length}</li><li>Clearance: {state.step_state?.[step]||'Not reached'}</li></ul></section>}
    {canAct&&stage==='Post-Ops'&&step==='eSign'&&!configuredAgreement.length&&<section className="panel entry"><h3>Agreement signing</h3>
      {state.agreement?.document&&<a href={docUrl(state.agreement.document)} target="_blank" rel="noopener noreferrer">View verified agreement PDF</a>}
      <label>Signing mode<select value={form.agreement_mode||'MANUAL'} onChange={e=>{setForm(current=>({...current,agreement_mode:e.target.value,agreement_file:null,confirm_agreement_mock:false}));check('agreement_signed',false);}}><option value="MANUAL">Manual signed agreement</option>{executionConfig?.ready&&<option value="MOCK">Test-only MOCK eSign</option>}</select></label>
      {(form.agreement_mode||'MANUAL')==='MANUAL'?<><label>Signed agreement PDF<input type="file" accept="application/pdf,.pdf" disabled={busy} onChange={e=>{val('agreement_file',e.target.files?.[0]||null);check('agreement_signed',false);}}/></label>
        {form.agreement_file&&<p>{form.agreement_file.name}</p>}
        <label className="check-row"><input type="checkbox" checked={!!checks.agreement_signed} disabled={!form.agreement_file||busy} aria-describedby={!form.agreement_file||busy?acceptanceReasonId+'-agreement-attest':undefined} onChange={e=>check('agreement_signed',e.target.checked)}/>I reviewed the signed agreement against the verified original and checked all required signatures and applicable stamp evidence.</label>{(!form.agreement_file||busy)&&<small className="form-disabled-reason" id={acceptanceReasonId+'-agreement-attest'}>{busyReason||'Select the signed agreement PDF first.'}</small>}
        <GuardedAction className="accent" disabled={busy||!form.agreement_file||!checks.agreement_signed||!state.agreement?.document?.sha256} reason={busy?'An action is in progress.':!state.agreement?.document?.sha256?'An issued agreement with a recorded hash is required.':!form.agreement_file?'Select the signed agreement PDF.':'Confirm that the agreement is signed.'} onClick={()=>{const upload=new FormData();upload.append('file',form.agreement_file);post('agreement/signed-copy?source_sha256='+encodeURIComponent(state.agreement.document.sha256)+'&confirm_manual=true',upload);}}>Verify signed agreement &amp; continue to eNACH</GuardedAction></>:<>
        <label className="check-row"><input type="checkbox" checked={!!form.confirm_agreement_mock} onChange={e=>val('confirm_agreement_mock',e.target.checked)}/>I understand MOCK is test-only and is not legally signed.</label><label>Remarks<textarea value={remarks} onChange={event=>setRemarks(event.target.value)}/></label><GuardedAction className="accent" disabled={busy||!executionConfig?.ready||!form.confirm_agreement_mock} reason={busy?'An action is in progress.':!executionConfig?.ready?'The approved test signing configuration is not ready.':'Confirm this is a mock signature.'} onClick={()=>post('esign',{remarks:remarks||'Test-only agreement signature',confirm_mock:true})}>Simulate agreement eSign</GuardedAction></>}
    </section>}
    {postOps&&step==='eSign'&&configuredAgreement.length>0&&<section className="panel entry"><h3>Configured document signing</h3><p>Complete each required document. Physical signing is independent of SignDesk; digital execution here is MOCK only.</p>{configuredAgreement.map(doc=>{
      const saved=agreement.signed_documents?.[doc.id], roleKeys=(doc.signers||[]).map(role=>doc.id+':'+role), confirmed=roleKeys.every(key=>checks[key]), mode=form['mode_'+doc.id]||(doc.signing_method==='DIGITAL'?'MOCK':'MANUAL'), file=form['file_'+doc.id], stampOk=!doc.estamp||checks['stamp_'+doc.id], allowed=mode==='MANUAL'?['MANUAL','BOTH'].includes(doc.signing_method):['DIGITAL','BOTH'].includes(doc.signing_method)&&executionConfig?.ready;
      const blocked=busy||!confirmed||!allowed||(mode==='MANUAL'? !file||!stampOk:!checks['mock_'+doc.id]);
      const reason=busyReason||(!allowed?'Signing mode is not permitted or MOCK is unavailable.':mode==='MANUAL'&&!file?'Select the signed PDF.':!confirmed?'Confirm every required signer.':mode==='MANUAL'&&!stampOk?'Verify the physical stamp evidence.':mode==='MOCK'&&!checks['mock_'+doc.id]?'Confirm this is test-only signing.':'');
      return <article className="panel entry" key={doc.id}><h4>{doc.title}</h4><a href={docUrl(doc)}>Download original PDF</a><p>{doc.estamp?'Stamp required':'No stamp required'}</p>{saved?<><p>{saved.mode==='MOCK'?'Test-only signed':'Verified'}</p><a href={docUrl(saved)}>View signed PDF</a></>:doc.signing_method==='NONE'?<p>Signature not required.</p>:!canAct?<p>Awaiting authorized officer verification.</p>:<><label>Signing method<select value={mode} onChange={e=>{setForm(current=>({...current,['mode_'+doc.id]:e.target.value,['file_'+doc.id]:null}));setChecks(current=>({...current,...Object.fromEntries([...roleKeys,'stamp_'+doc.id,'mock_'+doc.id].map(key=>[key,false]))}));}}>{['MANUAL','BOTH'].includes(doc.signing_method)&&<option value="MANUAL">Manual signed PDF</option>}{['DIGITAL','BOTH'].includes(doc.signing_method)&&<option value="MOCK">Digital MOCK only</option>}</select></label>{mode==='MANUAL'&&<><label>Signed PDF<input type="file" accept="application/pdf,.pdf" onChange={e=>{val('file_'+doc.id,e.target.files?.[0]||null);roleKeys.forEach(key=>check(key,false));check('stamp_'+doc.id,false);}}/></label>{doc.estamp&&<label className="check-row"><input type="checkbox" checked={!!checks['stamp_'+doc.id]} onChange={e=>check('stamp_'+doc.id,e.target.checked)}/>Verified physical stamp evidence</label>}</>}{(doc.signers||[]).map(role=><label key={role} className="check-row"><input type="checkbox" checked={!!checks[doc.id+':'+role]} onChange={e=>check(doc.id+':'+role,e.target.checked)}/>{mode==='MANUAL'?'Verified signature: ':'Confirm test signer: '}{role.replaceAll('_',' ')}</label>)}{mode==='MOCK'&&<label className="check-row"><input type="checkbox" checked={!!checks['mock_'+doc.id]} onChange={e=>check('mock_'+doc.id,e.target.checked)}/>I understand this is not a legally signed or stamped document.</label>}<GuardedAction className="accent" disabled={blocked} reason={reason} onClick={()=>{if(mode==='MANUAL'){const upload=new FormData();upload.append('file',file);doc.signers.forEach(role=>upload.append('confirmed_signers',role));upload.append('confirm_stamp',String(Boolean(stampOk)));post('agreement/documents/'+doc.id+'/manual',upload);}else post('agreement/documents/'+doc.id+'/mock',{remarks:'Test-only signing',confirm_mock:true,confirmed_signers:doc.signers});}}>{mode==='MANUAL'?'Verify signed PDF':'Simulate stamp and sign'}</GuardedAction></>}</article>;
    })}</section>}
    {canAct&&postOps&&step==='eNACH Mandate'&&<section className="panel entry">
      <h3>eNACH mandate · test only</h3>
      <p>Authorize the approved instalment of {formatIndianAmount(agreement.schedule?.emi)} per scheduled repayment. No real debit or customer link is sent in MOCK.</p>
      <p>Bank: {mandateBank.name||'Not available from KYC'} · Account: {mandateBank.last_four?'•••• '+mandateBank.last_four:'Not available from KYC'}</p>
      <p>Status: {mandate.status||'Not started'}</p>
      {!mandateReady&&<p className="muted-copy">Test mandate execution is disabled. Enable EASEBUZZ_MODE=MOCK in a non-production environment.</p>}
      {!canManageMandate&&<p className="muted-copy">Only the assigned workflow owner can register or refresh a mandate. An independent authorized officer can decide fallback.</p>}
      {!mandateEMI&&<p className="muted-copy">A verified signed agreement with an approved EMI is required.</p>}
      <GuardedAction className="secondary" disabled={busy} reason={busyReason} onClick={load}>Refresh recorded status</GuardedAction>
      {mandate.status==='PENDING'&&<>
        <p>Test authorization reference: {mandate.mandate_reference}. Customer authorization is simulated by the configured test outcome; a real link is not available.</p>
        <GuardedAction className="accent" disabled={mandateBlocked||!mandate.mandate_reference} reason={busy?'An action is in progress.':!mandateReady?'MOCK eNACH is not configured.':!canManageMandate?'Only the assigned workflow owner can refresh this mandate.':!mandateEMI?'A signed agreement with approved EMI is required.':'A saved test authorization reference is required.'} onClick={()=>post('enach/refresh',{mandate_reference:mandate.mandate_reference,remarks:'Check test authorization status'})}>Check test authorization status</GuardedAction>
        <p className="muted-copy">Pending attempts must be checked, not retried.</p>
      </>}
      {(mandate.attempts||[]).map(item=><details key={item.attempt} className="panel"><summary>Attempt {item.attempt} · {item.status}</summary><p>{item.mandate_reference}</p><ul>{(item.timeline||[{status:item.status,recorded_at:item.recorded_at}]).map((event,index)=><li key={index}>{event.status} · {event.recorded_at?formatDate(event.recorded_at):'Date unavailable'}</li>)}</ul></details>)}
      {!['PENDING','SUCCESS'].includes(mandate.status)&&<>
        <label>Test account reference<input value={mandateAccount} onChange={event=>val('account_reference',event.target.value)} aria-invalid={Boolean(mandateAccount&&!mandateReferenceValid)}/></label>
        {mandateAccount&&!mandateReferenceValid&&<p className="field-error">Enter at least four characters{mandateBank.last_four?' and end with the verified KYC account digits':''}.</p>}
        <GuardedAction className="accent" disabled={mandateBlocked||!mandateReferenceValid||state.fallback_payment?.status==='PENDING'} reason={busy?'An action is in progress.':!mandateReady?'MOCK eNACH is not configured.':!canManageMandate?'Only the assigned workflow owner can register this mandate.':!mandateEMI?'A signed agreement with approved EMI is required.':!mandateReferenceValid?'Enter the required test account reference matching KYC.':'Resolve pending fallback approval before retrying.'} onClick={()=>post('enach',{account_reference:mandateAccount.trim(),remarks:remarks||'Test only',retry:mandate.status==='FAILED'})}>{mandate.status==='FAILED'?'Retry failed test mandate':'Register test mandate'}</GuardedAction>
        <p className="muted-copy">A test account reference is required. A pending fallback approval must be decided before retrying.</p>
      </>}
      {mandate.status==='FAILED'&&<><h4>Fallback approval</h4>{state.fallback_payment?.status==='PENDING'?<><p>Pending independent approval · {state.fallback_payment.mode}</p><label>Decision remarks<input value={remarks} onChange={e=>setRemarks(e.target.value)}/></label>{['Approve','Reject'].map(action=><GuardedAction key={action} disabled={busy||!mandateReady||!ownerRole||Number(actorId)===Number(state.fallback_payment.maker_id)||!validRemarks||(action==='Approve'&&!state.fallback_payment.mandate_binding)} reason={busy?'An action is in progress.':!mandateReady?'MOCK eNACH is not configured.':!ownerRole?'An authorized officer is required.':Number(actorId)===Number(state.fallback_payment.maker_id)?'A different authorized officer must decide this fallback.':!validRemarks?'Enter decision remarks (at least two characters).':action==='Approve'&&!state.fallback_payment.mandate_binding?'Reject the old unbound fallback and submit a new request.':''} onClick={()=>post('enach/fallback/decision',{approve:action==='Approve',remarks})}>{action} fallback</GuardedAction>)}<p className="muted-copy">The maker cannot decide their own request. A different authorized officer must enter remarks.</p></>:<><label>Fallback method<select value={form.fallback_mode||''} onChange={e=>val('fallback_mode',e.target.value)}><option value="">Choose method</option><option>PDC</option><option>SI</option></select></label><label>Evidence reference<input value={form.fallback_evidence||''} onChange={e=>val('fallback_evidence',e.target.value)}/></label><GuardedAction disabled={mandateBlocked||!form.fallback_mode||!form.fallback_evidence||!mandateReferenceValid} reason={busy?'An action is in progress.':!mandateReady?'MOCK eNACH is not configured.':!canManageMandate?'The assigned workflow owner is required.':!mandateEMI?'A signed agreement with approved EMI is required.':!mandateReferenceValid?'Enter the required test account reference matching KYC.':!form.fallback_mode?'Choose a fallback method.':'Enter the fallback evidence reference.'} onClick={()=>post('enach/fallback',{account_reference:mandateAccount.trim(),fallback_mode:form.fallback_mode,fallback_details:{evidence_reference:form.fallback_evidence},remarks:remarks||'Fallback requested'})}>Submit fallback for approval</GuardedAction><p className="muted-copy">Enter the method, account reference and evidence before requesting approval.</p></>}</>}
    </section>}
    {canAct&&stage==='Post-Ops'&&step==='Pre-disbursement Clearance'&&<section className="panel entry"><h3>Pre-disbursement clearance</h3>{openPreDisbursalConditions.map(item=><div className="form-grid" key={item.id}><strong>{item.description} · {item.owner_role}</strong><label>Evidence reference<input readOnly={!conditionOwner(item)||item.status!=='OPEN'} value={form[`condition_${item.id}`]||''} onChange={event=>val(`condition_${item.id}`,event.target.value)}/></label><GuardedAction disabled={busy||!conditionOwner(item)||item.status!=='OPEN'||!form[`condition_${item.id}`]} reason={busyReason||(!conditionOwner(item)?'Only the condition owner or Admin may complete this condition.':item.status!=='OPEN'?'Only open conditions can be completed.':'Enter the condition evidence reference.')} onClick={()=>post(`conditions/${item.id}/complete`,{evidence_reference:form[`condition_${item.id}`],remarks:remarks||'Condition evidence recorded'})}>Mark condition complete</GuardedAction></div>)}<p className="muted-copy">Clearance is blocked until every Credit condition and required verified document is complete.</p><label>Remarks<textarea value={remarks} onChange={event=>setRemarks(event.target.value)}/></label><GuardedAction className="accent" disabled={busy||!clearanceReady} reason={busyReason||clearanceReason} onClick={()=>submit('pre-disbursement-clearance',{remarks})}>Complete clearance and send to QC</GuardedAction>{!clearanceReady&&<p role="status">Complete all required signatures, mandate or approved fallback, and credit conditions first.</p>}</section>}
    {stage==='QC'&&((step==='QC Checklist'&&!canAct)||step==='QC Approval'||step==='Rework')&&<section className="panel entry">
      <h3>{step==='Rework'?'QC rework record':'Recorded QC checklist'}</h3>
      {qc.status?<><p>Status: {qc.status}</p>{qc.maker_id!=null&&<p>Checklist maker: employee {qc.maker_id}</p>}{qc.approved_by!=null&&<p>Approved by employee {qc.approved_by}</p>}
        {Object.keys(qc.checks||{}).length>0&&<ul>{Object.entries(qc.checks).map(([code,confirmed])=><li key={code}>{qcChecks.find(item=>item.code===code)?.title||code.replaceAll('_',' ')}: {confirmed===true?'Confirmed':'Not confirmed'}</li>)}</ul>}
        {qc.failed_step&&<p>Returned to: {qc.failed_step}</p>}{qc.reason_code&&<p>Reason code: {qc.reason_code}</p>}{qc.remarks&&<p>{qc.remarks}</p>}</>:<p>No QC result recorded yet.</p>}
      {step==='Rework'&&<p>Corrections are performed in the returned workflow step, not here.</p>}
    </section>}
    {canAct&&stage==='QC'&&step==='QC Checklist'&&<section className="panel entry"><h3>QC checklist</h3>
      {qcChecks.map(item=><label className="check-row" key={item.code}><input type="checkbox" checked={checks[item.code]===true} onChange={event=>check(item.code,event.target.checked)}/>{item.title}</label>)}
      {qcChecks.length>0&&<p role="status">{qcChecks.filter(item=>checks[item.code]===true).length} of {qcChecks.length} confirmed</p>}
      {qcChecks.length>0&&!qcAllConfirmed&&<div className="entry"><p>Unchecked items require rework. Select the applicable Post-Ops step and reason; this returns the case for correction.</p>
        <div className="form-grid"><label>Failed Post-Ops step<select value={form.failed_step||''} onChange={event=>val('failed_step',event.target.value)}><option value="">Choose step</option>{qcReworkTargets.map(row=><option key={row.label} value={row.label} disabled={!!row.reason}>{row.label}</option>)}</select></label>
        <label>Rework reason code<select value={form.reason_code||''} onChange={event=>val('reason_code',event.target.value)}><option value="">Choose reason</option>{qcReasons.map(item=><option key={item.code} value={item.code}>{item.code} · {item.label||item.description}</option>)}</select></label></div>
        {[...new Set(qcReworkTargets.map(row=>row.reason).filter(Boolean))].map(reason=><p key={reason} className="muted-copy">{reason}</p>)}
      </div>}
      <label>QC remarks<textarea maxLength={1000} value={remarks} onChange={event=>setRemarks(event.target.value)}/></label>
      <GuardedAction className="accent" disabled={!!qcChecklistReason} reason={qcChecklistReason} onClick={()=>post('qc/checklist',{checks:Object.fromEntries(qcChecks.map(item=>[item.code,checks[item.code]===true])),failed_step:qcAllConfirmed?null:form.failed_step,reason_code:qcAllConfirmed?null:form.reason_code,remarks:remarks.trim()})}>Submit QC checklist</GuardedAction>
    </section>}
    {canAct&&stage==='QC'&&step==='QC Approval'&&<section className="panel entry"><h3>QC Approval</h3><p className="muted-copy">The checker must be different from the workflow owner, Post-Ops maker and QC checklist maker.</p>
      <label>Approval remarks<textarea maxLength={1000} value={remarks} onChange={event=>setRemarks(event.target.value)}/></label>
      <GuardedAction className="accent" disabled={!!qcApprovalReason} reason={qcApprovalReason} onClick={()=>post('qc/approval',{remarks:remarks.trim()})}>Approve QC and release to Disbursal</GuardedAction>
    </section>}
    {stage==='Disbursal'&&step==='Bank Verification'&&<VerificationChecklist title="Bank Verification" checks={[{id:'penny-drop',label:'Bank account',status:bank.result?(bank.override?'OVERRIDDEN':'VERIFIED'):'PENDING'}]} readOnly={!canAct||closed} getSaveDisabledReason={bankSaveReason} choices={['Verified','Mismatch','Cannot verify']} onSave={async(_check,choice,remarks)=>{const result=await post('bank-verification',{...bankFields,mock_account_name:null,override_reason_code:choice==='Verified'?null:form.override_reason_code||null,override_reason:choice==='Verified'?null:remarks,officer_decision:choice==='Verified'?'VERIFIED':choice==='Mismatch'?'MISMATCH':'FAILED'});return Boolean(result);}} renderContent={(_check,{readOnly,choice})=> <div className="verification-domain-content"><h4>Account for penny-drop check</h4><div className="verification-data-grid"><label>Account holder name<input disabled={readOnly} value={bankFields.beneficiary_name} maxLength={180} onChange={event=>val('beneficiary_name',event.target.value)}/></label><label>Account reference<input disabled={readOnly} value={readOnly?maskedBankReference:bankFields.account_reference} maxLength={100} onChange={event=>val('account_reference',event.target.value)}/></label><label>IFSC<input disabled={readOnly} value={bankFields.ifsc} maxLength={16} onChange={event=>val('ifsc',event.target.value)}/></label>{['Mismatch','Cannot verify'].includes(choice)&&<label>Override reason<select disabled={readOnly} value={form.override_reason_code||''} onChange={event=>val('override_reason_code',event.target.value)}><option value="">Choose active reason</option>{(options.bank_verification_reasons||[]).map(item=><option key={item.code} value={item.code}>{item.code} · {item.label||item.description}</option>)}</select></label>}</div>{bank.result&&<p>Automatic check result · {bank.result.status} · Match {bank.result.name_match_score}%</p>}</div>}/>}
    {stage==='Disbursal'&&step==='Disbursement Request'&&<section className="panel entry"><h3>Disbursement request</h3>
      <div className="form-grid"><label>Net payout amount<input readOnly value={netAmount??''}/></label><label>Beneficiary name<input readOnly value={bank.beneficiary_name||''}/></label><label>Account reference<input readOnly value={canAct?bank.account_reference||'':maskedBankReference}/></label><label>IFSC<input readOnly value={bank.ifsc||''}/></label></div>
      {canAct?<><p>Beneficiary and net payout are locked to verified bank and approved sanction evidence. Request an authorized correction if they are incorrect.</p>
        {!options.payment_mode_rules&&<p role="alert">Approved disbursement payment mode rules are missing. Ask a policy administrator to configure and publish them for this product before payout.</p>}
        <div className="form-grid"><label>Payment mode<select value={form.payment_mode||''} onChange={event=>val('payment_mode',event.target.value)}><option value="">Choose by policy</option>{allowedModes.map(item=><option key={item}>{item}</option>)}</select></label><label>Disbursement date<input type="date" value={form.disbursement_date||''} onChange={event=>val('disbursement_date',event.target.value)}/></label></div>
        <label>Remarks<textarea maxLength={1000} value={remarks} onChange={event=>setRemarks(event.target.value)}/></label><GuardedAction className="accent" disabled={!!requestReason} reason={requestReason} onClick={()=>post('disbursement-request',{amount:netAmount,beneficiary_name:bank.beneficiary_name,account_reference:bank.account_reference,ifsc:bank.ifsc,payment_mode:form.payment_mode,disbursement_date:form.disbursement_date,remarks:remarks.trim()})}>Submit for approval</GuardedAction>
      </>:<p>{payoutProposal.payment_mode||'No request recorded'} {payoutProposal.disbursement_date||''}</p>}
    </section>}
    {stage==='Disbursal'&&step==='Disbursement Approval'&&<section className="panel entry"><h3>Disbursement approval · maker-checker</h3><p>Only a different officer with the approved amount authority can decide. Super Admin cannot approve or reject.</p>
      {pendingDisbursement?<><p>{formatIndianAmount(pendingDisbursement.proposed?.amount)} · {pendingDisbursement.proposed?.payment_mode} · {pendingDisbursement.proposed?.beneficiary_name}</p><p>Maker employee ID {pendingDisbursement.maker_id} · Authority {pendingDisbursement.proposed?.authority_role||'Not recorded'}</p>{canAct&&<><label>Approval comment<textarea maxLength={1000} value={remarks} onChange={event=>setRemarks(event.target.value)}/></label><div className="button-row"><GuardedAction className="accent" disabled={!!checkerReason} reason={checkerReason} onClick={()=>post(`disbursement-approval/${pendingDisbursement.id}`,{decision:'APPROVE',comment:remarks.trim()})}>Approve request</GuardedAction><label>Rejection reason<select value={form.reason_code||''} onChange={event=>val('reason_code',event.target.value)}><option value="">Choose reason</option>{(options.disbursement_reasons||[]).map(item=><option key={item.code} value={item.code}>{item.code} · {item.label||item.description}</option>)}</select></label><GuardedAction disabled={!!rejectReason} reason={rejectReason} onClick={()=>post(`disbursement-approval/${pendingDisbursement.id}`,{decision:'REJECT',comment:remarks.trim(),reason_code:form.reason_code})}>Reject and return to request</GuardedAction></div></>}</>:<p>{payoutApproval.status?'Recorded decision: '+payoutApproval.status:'No pending disbursement request.'}</p>}
    </section>}
    {stage==='Disbursal'&&step==='Payout (UTR)'&&<section className="panel entry"><h3>Payout · MOCK</h3><p>Net payout {formatIndianAmount(state.disbursement_request?.amount)} · {state.disbursement_request?.payment_mode}</p><p>Recorded status: {state.payout?.status||'Not started'}</p>{state.payout?.utr&&<p>Test UTR: {state.payout.utr} · Reconciliation: {state.reconciliation_status}</p>}{canAct&&<><label>Remarks<textarea maxLength={500} value={remarks} onChange={event=>setRemarks(event.target.value)}/></label><GuardedAction className="accent" disabled={!!executeReason} reason={executeReason} onClick={()=>post('payout',{remarks:remarks.trim()})}>Execute test payout</GuardedAction><p className="muted-copy">{data.payout_configuration?.mock_ready!==true?'Payout is disabled: explicitly enable MOCK in a non-production environment.':['PENDING','TIMEOUT'].includes(state.payout?.status)?'Payout is uncertain; do not send another payment. Reconciliation is required.':'Test payout only. Approved amount and beneficiary details cannot be edited here.'}</p></>}{state.payout?.status==='SUCCESS'&&<><h4>Post-disbursement documents</h4>{(state.payout.post_documents||[]).map(doc=><p key={doc.id}><a href={docUrl(doc)}>{doc.title} · Download unsigned test PDF</a></p>)}{state.payout.document_status!=='ISSUED'&&<p role="status">{state.payout.document_error||'Output documents are pending.'}</p>}<p>Events: {(state.payout.events||[]).filter(item=>item.status==='PUBLISHED').length} / {(state.payout.events||[]).length} published</p>{ownerRole&&ownerMatches&&!roleCodes.includes('SUPER_ADMIN')&&<GuardedAction className="secondary" disabled={busy||data.payout_configuration?.mock_ready!==true} reason={busy?'An action is in progress.':'MOCK payout is not enabled in this environment.'} onClick={()=>post('payout/outputs',{})}>Retry output generation and event publication</GuardedAction>}<p className="muted-copy">Output retry never initiates another payout.</p></>}</section>}

  </div>;
}
