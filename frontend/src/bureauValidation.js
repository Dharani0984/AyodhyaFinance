export function validateBureauSection(values={}, completionStatus='COMPLETE', today=new Date()) {
  const errors={};
  const complete=completionStatus==='COMPLETE';
  const number=(key,label,{min,max,integer=false,required=complete}={})=>{
    const raw=values[key];
    if(raw==null||String(raw).trim()===''){
      if(required)errors[key]=`${label} is required.`;
      return;
    }
    const value=Number(raw);
    if(!Number.isFinite(value)||(integer&&!Number.isInteger(value))||value<min||(max!=null&&value>max))
      errors[key]=max==null?`${label} must be ${min} or more.`:`${label} must be between ${min} and ${max}${integer?' whole number':''}.`;
  };
  number('score','CIBIL score',{min:300,max:900});
  number('active_loans','Active loan count',{min:0,max:50,integer:true});
  number('overdue_amount','Overdue amount',{min:0});
  const reportDate=String(values.report_date||'').trim();
  if(!reportDate){if(complete)errors.report_date='Report date is required.';}
  else {
    const parsed=new Date(`${reportDate}T00:00:00`);
    const todayDate=new Date(today.getFullYear(),today.getMonth(),today.getDate());
    if(Number.isNaN(parsed.getTime()))errors.report_date='Enter a valid report date.';
    else if(parsed>todayDate)errors.report_date='Report date cannot be in the future.';
  }
  const notes=String(values.analyst_notes||'').trim();
  if((complete||notes)&&notes.length<10)errors.analyst_notes='Notes must contain at least 10 characters.';
  return errors;
}
